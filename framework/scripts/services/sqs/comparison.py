"""Static SQS comparison methods; container rules include their recursive contents."""

from dataclasses import replace
from functools import partial

from comparison.contracts import compare_producer_forms
from comparison.methods import REFERENCE, properties

from .references import REFERENCES

RULES = {
    "SQS.Queue": properties(
        objects="""
            RedriveAllowPolicy
            RedrivePolicy
            Tags[]
        """,
        scalars="""
            ContentBasedDeduplication
            DeduplicationScope
            DelaySeconds
            FifoQueue
            FifoThroughputLimit
            KmsDataKeyReusePeriodSeconds
            MaximumMessageSize
            MessageRetentionPeriod
            QueueName
            ReceiveMessageWaitTimeSeconds
            SqsManagedSseEnabled
            Tags[].Key
            Tags[].Value
            VisibilityTimeout
        """,
        tags="""
            Tags
        """,
    ),
    "SQS.QueuePolicy": properties(
        objects="""
            PolicyDocument
        """,
        ordered="""
            Queues
        """,
        references="""
            Queues[]
        """,
    ),
}

RULES["SQS.Queue"]["KmsMasterKeyId"] = replace(
    REFERENCE,
    forms=REFERENCES.format_limits["SQS.Queue.KmsMasterKeyId"],
    form_compare=partial(compare_producer_forms, "KMS.Key"),
)
