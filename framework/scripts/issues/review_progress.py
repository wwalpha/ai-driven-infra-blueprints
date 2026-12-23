"""Bounded, resumable LLM Review of one immutable Scan; no source or report reads."""

import hashlib
import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from model.sources import publication_lock
from utils.file_operations import atomic_replace_file
from utils.json_format import exact, fingerprint, strict_json

from .artifact import validate_artifact
from .reader import read_scan_artifact
from .records import identifier
from .review import (
    assigned_diagnostics,
    diagnostic_index,
    required_text,
    review_additions,
    review_snapshot,
    reviewed_ids,
    validate_confirmations,
    validate_diagnostic_decisions,
    validate_review,
    validate_review_unverified,
)
from .review_paging import PAGE_TARGET, pages

SECTIONS = (
    "naming_context",
    "human_confirmations",
    "naming",
    "judgments",
    "diagnostics",
    "additions",
)
DEFAULT_MAX_BYTES = 32768
Json = dict[str, Any]


def external_path(root: Path, path: Path) -> Path:
    path = path.resolve()
    if path.is_relative_to(root.resolve()):
        raise ValueError("Review artifacts/checkpoints must be outside the repository")
    return path


def encoded(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False) + "\n"


def index_items(items: list[Json], section: str) -> dict[str, Json]:
    ids = [required_text(item, "id") for item in items]
    reviewed_ids(ids, ids, section)
    return dict(zip(ids, items, strict=True))


def accepted_results(state: Json, section: str) -> dict[str, Json]:
    return {k: r for k, r in state["results"][section].items() if r["reviewed"] is True}


class ReviewController:
    """Each operation locks, reloads, validates and atomically replaces one checkpoint."""

    def __init__(self, root: Path, artifact_path: Path, state_path: Path) -> None:
        self.root = root.resolve()
        self.path = external_path(self.root, state_path)
        self.artifact_path = external_path(self.root, artifact_path)
        if self.path == self.artifact_path:
            raise ValueError("checkpoint must differ from Scan artifact")
        loaded = read_scan_artifact(self.artifact_path)
        self._artifact = loaded.artifact
        self._rule_index = loaded.rule_index
        pending_ids = set(loaded.pending_name_ids)
        pending_names = [
            name
            for name in self._artifact["naming"]["names"]
            if name["id"] in pending_ids
        ]
        self._verified_bytes = None
        a = self._artifact
        if a.get("root") != str(self.root):
            raise ValueError("invalid scan artifact/root")
        try:
            validate_confirmations(
                a["human_confirmations"], a["environment"], a["target"]
            )
        except (ValueError, KeyError, TypeError, AttributeError):
            raise ValueError("Scan artifact: invalid human_confirmations") from None
        self._identity = dict(
            scan_id=a["scan_id"],
            artifact_digest=loaded.raw_sha256,
            naming_context_id=a["naming_context_id"],
            scope={key: a[key] for key in ("environment", "target", "services")},
        )
        context = a["naming_context"]
        contexts = [
            dict(
                id=a["naming_context_id"],
                context={k: v for k, v in context.items() if k != "rules"},
            )
        ]
        for kind, rules in context.get("rules", {}).items():
            contexts.extend(
                dict(
                    id=identifier([a["naming_context_id"], kind, i]),
                    namespace=kind,
                    rule=rule,
                )
                for i, rule in enumerate(rules)
            )
        self._base = {
            "naming_context": index_items(contexts, "naming context"),
            "human_confirmations": index_items(
                a["human_confirmations"]["confirmations"], "Human confirmation"
            ),
            "naming": index_items(pending_names, "naming"),
            "judgments": index_items(a["judgments"], "judgment"),
            "additions": {
                "final": dict(
                    id="final",
                    instruction="Confirm additional Issues / Unverified are finalized; include any remaining current findings.",
                )
            },
        }
        diagnostic_index(a["ordinary"], a["services"])

    @property
    def identity(self) -> Json:
        return deepcopy(self._identity)

    @property
    def artifact(self) -> Json:
        return deepcopy(self._artifact)

    def _sections(self, state: Json) -> dict[str, dict[str, Json]]:
        results = state["results"]["judgments"]
        assignments = {
            key: result["assignment"]
            for key, result in results.items()
            if "assignment" in result
        }
        known = [item for item in self._artifact["judgments"] if item["id"] in results]
        ordinary, _ = assigned_diagnostics(
            dict(self._artifact, judgments=known), assignments
        )
        return {
            **self._base,
            "diagnostics": diagnostic_index(ordinary, self._artifact["services"]),
        }

    def _next_section(self, state: Json, sections) -> str | None:
        return next(
            (
                s
                for s in SECTIONS
                if set(sections[s]) - accepted_results(state, s).keys()
            ),
            None,
        )

    def _issues(self, results):
        return [
            item for s in SECTIONS for r in results[s].values() for item in r["issues"]
        ]

    def _review(self, state: Json) -> Json:
        results = state["results"]
        return dict(
            scan_id=self._identity["scan_id"],
            reviewed_naming_context_id=self._identity["naming_context_id"],
            reviewed_names=list(results["naming"]),
            reviewed_judgments=list(results["judgments"]),
            reviewed_confirmations=list(results["human_confirmations"]),
            diagnostic_assignments={
                key: r["assignment"]
                for key, r in results["judgments"].items()
                if "assignment" in r
            },
            diagnostic_decisions=[
                r["decision"] for r in results["diagnostics"].values()
            ],
            issues=self._issues(results),
            unverified=[
                item
                for s in SECTIONS
                for r in results[s].values()
                for item in r["unverified"]
            ],
        )

    def _validate_result(self, section: str, item: Json, result: Json) -> None:
        fields = {"id", "reviewed", "reason", "evidence", "issues", "unverified"}
        if section == "judgments" and "message" in item:
            fields.add("assignment")
        if section == "diagnostics":
            fields.add("decision")
        exact(result, fields, "Review result " + item["id"])
        if result["id"] != item["id"] or result["reviewed"] is not True:
            raise ValueError("explicit reviewed=true required for " + item["id"])
        required_text(result, "reason")
        required_text(result, "evidence")
        if "assignment" in fields:
            assigned_diagnostics(
                dict(self._artifact, ordinary=[], judgments=[item]),
                {item["id"]: result["assignment"]},
            )
        if "decision" in fields:
            confirmations = self._base["human_confirmations"]
            validate_diagnostic_decisions(
                [item], [result["decision"]], confirmations, self._artifact["services"]
            )
        review_additions(self._artifact, result["issues"], self._rule_index)
        validate_review_unverified(self._artifact, result["unverified"])

    def _batch_id(self, section: str, ids: list[str]) -> str:
        return fingerprint([self._identity, section, sorted(ids)])

    def _check_artifact(self) -> None:
        if (
            hashlib.sha256(self.artifact_path.read_bytes()).hexdigest()
            != self._identity["artifact_digest"]
        ):
            raise ValueError("Scan artifact changed during Review")

    def _load(self) -> tuple[Json, Json, list[Json] | None]:
        """Return state, section indexes and any pages rebuilt during verification."""
        self._check_artifact()
        raw = self.path.read_bytes()
        envelope = strict_json(raw)
        # Only byte-identical output of this controller's successful atomic write.
        if raw == self._verified_bytes:
            state = envelope["state"]
            return state, self._sections(state), None
        exact(envelope, {"schema", "state", "digest"}, "Review checkpoint")
        state = envelope["state"]
        if (
            type(envelope["schema"]) is not int
            or envelope["schema"] != 1
            or envelope["digest"] != fingerprint(state)
        ):
            raise ValueError("corrupt/unsupported Review checkpoint")
        exact(state, {"identity", "results", "pending", "complete"}, "Review state")
        if state["identity"] != self._identity:
            raise ValueError("Review checkpoint Scan/context/digest/scope mismatch")
        exact(state["results"], SECTIONS, "Review result sections")
        if any(not isinstance(r, dict) for r in state["results"].values()):
            raise ValueError("corrupt Review result index")
        sections = self._sections(state)
        material = self._validate_checkpoint(state, sections)
        return state, sections, material

    def _validate_checkpoint(self, state, sections):
        incomplete = False
        for section in SECTIONS:
            results = state["results"][section]
            if set(results) - sections[section].keys():
                raise ValueError("unknown Review IDs in " + section)
            for key, result in results.items():
                try:
                    # Keep final findings as a draft when dependencies need re-review.
                    draft = section == "additions" and result.get("reviewed") is False
                    self._validate_result(
                        section,
                        sections[section][key],
                        dict(result, reviewed=True) if draft else result,
                    )
                except (ValueError, KeyError, TypeError) as error:
                    raise ValueError(
                        f"invalid checkpoint {section}/{key}: {error}"
                    ) from error
            if (
                incomplete
                and results
                and (section != "additions" or accepted_results(state, section))
            ):
                raise ValueError("out-of-order Review confirmation in " + section)
            incomplete = (
                incomplete
                or accepted_results(state, section).keys() != sections[section].keys()
            )
        if type(state["complete"]) is not bool or state["complete"] == incomplete:
            raise ValueError("corrupt Review completion state")
        pending = state["pending"]
        if pending is not None:
            exact(
                pending,
                {
                    "batch_id",
                    "section",
                    "ids",
                    *(["paging"] if "paging" in pending else []),
                },
                "pending batch",
            )
            section, ids = pending["section"], pending["ids"]
            if (
                section != self._next_section(state, sections)
                or not isinstance(ids, list)
                or not ids
            ):
                raise ValueError("invalid pending Review batch")
            accepted = accepted_results(state, section)
            remaining = [key for key in sections[section] if key not in accepted]
            if ids != remaining[: len(ids)] or pending["batch_id"] != self._batch_id(
                section, ids
            ):
                raise ValueError("corrupt pending Review batch IDs")
            if "paging" in pending:
                return self._paging_pages(state, sections)
        return None

    def _write(self, state: Json) -> None:
        content = encoded(dict(schema=1, state=state, digest=fingerprint(state)))
        atomic_replace_file(self.path, content, fsync=True)
        self._verified_bytes = content.encode("utf-8")

    def _status(self, state: Json, sections, *, validated=False) -> Json:
        counts = {s: len(accepted_results(state, s)) for s in SECTIONS}
        next_section = next((s for s in SECTIONS if counts[s] < len(sections[s])), None)
        error = None
        if next_section is None and not validated:
            try:
                validate_review(
                    self._artifact,
                    self._review(state),
                    naming_ids=self._base["naming"],
                    rule_index=self._rule_index,
                )
            except (ValueError, KeyError, TypeError) as failure:
                error = str(failure)
        return dict(
            scan_id=self._identity["scan_id"],
            automatically_reviewed_names=len(self._artifact["naming"]["names"])
            - len(self._base["naming"]),
            scope=deepcopy(self._identity["scope"]),
            sections={
                s: dict(
                    total=len(sections[s]),
                    reviewed=counts[s],
                    remaining=len(sections[s]) - counts[s],
                    pending_dependency=s == "diagnostics"
                    and set(self._base["judgments"])
                    != state["results"]["judgments"].keys(),
                )
                for s in SECTIONS
            },
            next_section=next_section,
            complete=next_section is None and error is None,
            exportable=next_section is None and error is None,
            **({"validation_error": error} if error else {}),
            **(
                {"paging": self._paging_status(state["pending"])}
                if state["pending"] and "paging" in state["pending"]
                else {}
            ),
        )

    def initialize(self) -> Json:
        # Use the existing OS/process + thread mutex with a per-checkpoint namespace.
        with publication_lock(self.path, read_only=True):
            if self.path.exists():
                state, sections, _ = self._load()
            else:
                self._check_artifact()
                state = dict(
                    identity=self._identity,
                    results={s: {} for s in SECTIONS},
                    pending=None,
                    complete=False,
                )
                sections = self._sections(state)
                self._write(state)
            return self._status(state, sections)

    def status(self) -> Json:
        with publication_lock(self.path, read_only=True):
            state, sections, _ = self._load()
            return self._status(state, sections)

    def _material(self, section: str, item: Json) -> Json:
        a = self._artifact
        material = dict(item=item)
        if section in {"naming", "judgments", "diagnostics"}:
            material["human_confirmations"] = [
                h
                for h in self._base["human_confirmations"].values()
                if (item.get("service") is None or h["service"] == item["service"])
                and (
                    h["scope"] == {k: item.get(k) for k in ("resource", "property")}
                    or any(e["diagnostic_id"] == item["id"] for e in h["exceptions"])
                )
            ]
            material["reviewed_human_context"] = dict(
                artifact=str(self.artifact_path),
                section="human_confirmations",
                service=item.get("service"),
                detail="detail --section human_confirmations --offset 0 --limit 20",
            )
        if section == "naming":
            kind = item["resourceType"].partition(".")[0]
            material["naming_rule_refs"] = [
                k for k in a["naming_context"].get("rules", {}) if k in {"common", kind}
            ]
        if section == "judgments":
            material["selected_services"] = a["services"]
        return material

    def _candidate(self, section, candidate_ids, items):
        candidate = dict(
            scan_id=self._identity["scan_id"],
            section=section,
            batch_id=self._batch_id(section, candidate_ids),
            expected_ids=candidate_ids,
            items=items,
            submission_contract={
                "top_level": ["batch_id", "section", "results"],
                "result_fields": [
                    "id",
                    "reviewed",
                    "reason",
                    "evidence",
                    "issues",
                    "unverified",
                ],
                "reviewed": "must be true",
                "reason_and_evidence": "non-empty text",
                "ids": "exactly expected_ids, once each",
                "assignment": "required for judgments items with message",
                "decision": "required for diagnostics",
            },
        )
        if section == "naming":
            kinds = {ref for m in candidate["items"] for ref in m["naming_rule_refs"]}
            context = self._artifact["naming_context"]
            candidate["naming_context"] = {
                **context,
                "rules": {
                    k: v for k, v in context.get("rules", {}).items() if k in kinds
                },
            }
        return candidate

    def _single_candidate(self, state, sections, section, key):
        material = self._material(section, sections[section][key])
        if section == "additions" and key in state["results"][section]:
            material["previous_result"] = state["results"][section][key]
        return self._candidate(section, [key], [material])

    def _paging_pages(self, state, sections):
        pending = state["pending"]
        paging = pending["paging"]
        exact(
            paging,
            {"id", "material_digest", "page_target", "page_count", "confirmed"},
            "Review paging",
        )
        if (
            len(pending["ids"]) != 1
            or paging["id"] != pending["ids"][0]
            or type(paging["page_target"]) is not int
            or paging["page_target"] != PAGE_TARGET
        ):
            raise ValueError("corrupt Review paging identity/conditions")
        candidate = self._single_candidate(
            state, sections, pending["section"], paging["id"]
        )
        result = pages(candidate)
        if (
            type(paging["page_count"]) is not int
            or paging["page_count"] != len(result)
            or paging["material_digest"] != result[0]["material_digest"]
            or not isinstance(paging["confirmed"], dict)
        ):
            raise ValueError("corrupt Review paging material")
        for index, digest in paging["confirmed"].items():
            if (
                not isinstance(index, str)
                or not index.isascii()
                or not index.isdecimal()
                or str(int(index)) != index
                or int(index) >= len(result)
                or digest != result[int(index)]["page_digest"]
            ):
                raise ValueError("corrupt Review page confirmation")
        return result

    def _paging_status(self, pending):
        paging = pending["paging"]
        missing = [
            i for i in range(paging["page_count"]) if str(i) not in paging["confirmed"]
        ]
        return dict(
            id=paging["id"],
            page_count=paging["page_count"],
            confirmed_pages=len(paging["confirmed"]),
            unconfirmed_pages=missing,
            submittable=not missing,
        )

    def _paging_next(self, pending, max_bytes):
        paging = pending["paging"]
        output = dict(
            section=pending["section"],
            batch_id=pending["batch_id"],
            expected_ids=pending["ids"],
            id=paging["id"],
            page_count=paging["page_count"],
            confirmed_pages=len(paging["confirmed"]),
            material_digest=paging["material_digest"],
            page_command="review page --section <section> --id <id> --batch-id <batch_id> --page-index <index>",
        )
        if len(encoded(output).encode("utf-8")) > min(max_bytes, DEFAULT_MAX_BYTES):
            raise ValueError("Review paging metadata exceeds output limit")
        return output

    def page(
        self,
        section,
        key,
        batch_id,
        page_index,
        *,
        confirm=False,
        material_digest=None,
        page_digest=None,
    ):
        with publication_lock(self.path, read_only=True):
            state, sections, material = self._load()
            pending = state["pending"]
            if (
                not pending
                or "paging" not in pending
                or pending["section"] != section
                or pending["batch_id"] != batch_id
                or pending["ids"] != [key]
            ):
                raise ValueError("Review page batch/section/ID mismatch")
            result = (
                material
                if material is not None
                else self._paging_pages(state, sections)
            )
            if type(page_index) is not int or not 0 <= page_index < len(result):
                raise ValueError("unknown Review page")
            page = result[page_index]
            if confirm:
                if (
                    material_digest != page["material_digest"]
                    or page_digest != page["page_digest"]
                ):
                    raise ValueError("Review page digest mismatch")
                pending["paging"]["confirmed"][str(page_index)] = page_digest
                self._write(state)
                return self._paging_status(pending)
            return deepcopy(page)

    def next_batch(self, limit: int = 20, max_bytes: int = DEFAULT_MAX_BYTES) -> Json:
        if limit < 1 or max_bytes < 256:
            raise ValueError("Review limit must be positive and max_bytes at least 256")
        effective_max_bytes = min(max_bytes, DEFAULT_MAX_BYTES)
        with publication_lock(self.path, read_only=True):
            state, sections, _ = self._load()
            section = self._next_section(state, sections)
            if section is None:
                return self._status(state, sections)
            if state["pending"] and "paging" in state["pending"]:
                return self._paging_next(state["pending"], max_bytes)
            accepted = accepted_results(state, section)
            remaining = [key for key in sections[section] if key not in accepted]
            items: list[Json] = []
            output: Json = {}
            ids: list[str] = []
            for key in remaining[:limit]:
                material = self._material(section, sections[section][key])
                if section == "additions" and key in state["results"][section]:
                    material["previous_result"] = state["results"][section][key]
                candidate_ids = [*ids, key]
                candidate = self._candidate(section, candidate_ids, [*items, material])
                size = len(encoded(candidate).encode("utf-8"))
                if size > effective_max_bytes:
                    if not items:
                        material_pages = pages(candidate)
                        pending = dict(
                            batch_id=candidate["batch_id"],
                            section=section,
                            ids=[key],
                            paging=dict(
                                id=key,
                                material_digest=material_pages[0]["material_digest"],
                                page_target=PAGE_TARGET,
                                page_count=len(material_pages),
                                confirmed={},
                            ),
                        )
                        output = self._paging_next(pending, max_bytes)
                        state["pending"] = pending
                        self._write(state)
                        return output
                    break
                ids, items, output = candidate_ids, candidate["items"], candidate
            state["pending"] = dict(
                batch_id=output["batch_id"], section=section, ids=ids
            )
            self._write(state)
            return deepcopy(output)

    def submit(self, submission: Json, *, validate_only: bool = False) -> Json:
        exact(submission, {"batch_id", "section", "results"}, "Review submission")
        section = submission["section"]
        if section not in SECTIONS or not isinstance(submission["results"], list):
            raise ValueError("invalid Review section/results")
        results = index_items(submission["results"], "batch")
        ids = list(results)
        if not ids or submission["batch_id"] != self._batch_id(section, ids):
            raise ValueError("Review Batch ID/target IDs mismatch")
        with publication_lock(self.path, read_only=True):
            state, sections, _ = self._load()
            accepted = accepted_results(state, section)
            if any(key in accepted for key in ids):
                if all(
                    key in accepted and accepted[key] == result
                    for key, result in results.items()
                ):
                    if validate_only:
                        return {
                            "valid": True,
                            "batch_id": submission["batch_id"],
                            "section": section,
                        }
                    return self._status(state, sections)
                raise ValueError("Review conflict: implicit overwrite prohibited")
            pending = state["pending"]
            if (
                pending is None
                or pending["batch_id"] != submission["batch_id"]
                or pending["section"] != section
                or set(pending["ids"]) != set(ids)
            ):
                raise ValueError("Review Batch not issued or incomplete/stale IDs")
            if "paging" in pending and not self._paging_status(pending)["submittable"]:
                raise ValueError("Review pages remain unconfirmed")
            results = {key: results[key] for key in pending["ids"]}
            for key, result in results.items():
                try:
                    self._validate_result(section, sections[section][key], result)
                except (ValueError, KeyError, TypeError) as error:
                    raise ValueError(
                        f"invalid Review {section}/{key}: {error}"
                    ) from error
            candidate = dict(state, results=dict(state["results"]))
            candidate["results"][section] = dict(
                state["results"][section], **deepcopy(results)
            )
            candidate["pending"] = None
            candidate_sections = (
                self._sections(candidate) if section == "judgments" else sections
            )
            self._validate_candidate(candidate, candidate_sections)
            if validate_only:
                return {
                    "valid": True,
                    "batch_id": submission["batch_id"],
                    "section": section,
                }
            self._write(candidate)
            return self._status(candidate, candidate_sections, validated=True)

    def _validate_candidate(self, state: Json, sections) -> None:
        state["complete"] = self._next_section(state, sections) is None
        if state["complete"]:
            # Full validation already checks additions against assigned diagnostics.
            validate_review(
                self._artifact,
                self._review(state),
                naming_ids=self._base["naming"],
                rule_index=self._rule_index,
            )
        else:
            issues = self._issues(state["results"])
            if not issues:
                return
            additions = review_additions(self._artifact, issues, self._rule_index)
            ordinary = sections["diagnostics"].values()
            diagnostic_index([*ordinary, *additions], self._artifact["services"])

    def inspect(self, section: str, key: str) -> Json:
        with publication_lock(self.path, read_only=True):
            state, _, _ = self._load()
            if section not in SECTIONS or key not in state["results"][section]:
                raise ValueError("unknown recorded Review section/ID")
            result = state["results"][section][key]
            return dict(
                scan_id=self._identity["scan_id"],
                section=section,
                id=key,
                result=result,
                result_digest=fingerprint(result),
            )

    def revise(self, revision: Json) -> Json:
        exact(
            revision,
            {"scan_id", "section", "id", "expected_digest", "reason", "result"},
            "Review revision",
        )
        required_text(revision, "reason")
        digest = required_text(revision, "expected_digest")
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("invalid expected Review result digest")
        section, key = required_text(revision, "section"), required_text(revision, "id")
        with publication_lock(self.path, read_only=True):
            state, sections, _ = self._load()
            if revision["scan_id"] != self._identity["scan_id"]:
                raise ValueError("Review revision Scan mismatch")
            if section not in SECTIONS or key not in accepted_results(state, section):
                raise ValueError("revision requires an accepted section/ID")
            current, result = state["results"][section][key], revision["result"]
            self._validate_result(section, sections[section][key], result)
            if current == result:
                return self._status(state, sections)
            if fingerprint(current) != digest:
                raise ValueError(
                    "Review revision conflict: expected result digest differs"
                )
            candidate = deepcopy(state)
            candidate["results"][section][key] = deepcopy(result)
            if section == "judgments":
                before = sections["diagnostics"]
                sections = self._sections(candidate)
                after = sections["diagnostics"]
                for diagnostic_id in list(candidate["results"]["diagnostics"]):
                    old, new = before[diagnostic_id], after.get(diagnostic_id)
                    if new is None or dict(old, assignment=None) != dict(
                        new, assignment=None
                    ):
                        del candidate["results"]["diagnostics"][diagnostic_id]
            if section != "additions" and candidate["results"]["additions"]:
                candidate["results"]["additions"]["final"]["reviewed"] = False
            pending = candidate["pending"]
            candidate["pending"] = None
            if (
                pending
                and "paging" in pending
                and self._next_section(candidate, sections) == pending["section"]
                and pending["ids"][0] in sections[pending["section"]]
            ):
                material = self._single_candidate(
                    candidate, sections, pending["section"], pending["ids"][0]
                )
                if fingerprint(material) == pending["paging"]["material_digest"]:
                    candidate["pending"] = pending
            for name in SECTIONS:
                for result_id, retained in candidate["results"][name].items():
                    self._validate_result(
                        name,
                        sections[name][result_id],
                        dict(retained, reviewed=True)
                        if name == "additions"
                        else retained,
                    )
            self._validate_candidate(candidate, sections)
            self._write(candidate)
            return self._status(candidate, sections, validated=True)

    def export(self, path: Path) -> Json:
        path = external_path(self.root, path)
        if path in {self.path, self.artifact_path}:
            raise ValueError("Review export must differ from checkpoint/Scan")
        with publication_lock(self.path, read_only=True):
            state, sections, _ = self._load()
            if not state["complete"]:
                raise ValueError(
                    "incomplete Review; remaining IDs: "
                    + encoded(self._status(state, sections)).strip()
                )
            review = self._review(state)
            validate_artifact(self._artifact)
            review_snapshot(self._artifact, review)
            atomic_replace_file(path, encoded(review), fsync=True)
            return dict(
                scan_id=self._identity["scan_id"], review=str(path), complete=True
            )
