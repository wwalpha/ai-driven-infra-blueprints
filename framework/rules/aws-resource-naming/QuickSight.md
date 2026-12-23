# QuickSight Resource Naming Rules

Follow the [common rules](../aws-resource-naming.md) for the common scope, exclusions, Name tag policy, and component rules.

## Naming patterns

| AWS service | AWS resource | Catalog resource types | Naming target | Pattern |
| --- | --- | --- | --- | --- |
| Amazon QuickSight | Group | `QuickSight.Group` | `GroupName` | `{{purpose}}` |
| Amazon QuickSight | Data source | `QuickSight.DataSource` | `DataSourceId` | `qsds-{{application}}-{{environment}}-{{source_type}}-{{purpose}}` |
| Amazon QuickSight | VPC connection | `QuickSight.VPCConnection` | `Name` | `qsvc-{{application}}-{{environment}}-{{purpose}}[-{{suffix}}]` |

## Service-specific constraints

- Amazon QuickSight Group `GroupName` uses a human-confirmed lower-kebab-case purpose, without an inferred prefix or suffix. The AWS API requires at least one character and accepts printable Latin-1 characters.
- Amazon QuickSight DataSource `Name` may contain Japanese business display text. In `DataSourceId`, `source_type` expresses the connection type, such as `athena` or `snowflake`, in lowercase; `purpose` must be a human-confirmed value identifying the data source's use, such as a department or information category. DataSource and VPCConnection `Name` are display names of 1–128 characters, handled separately from `DataSourceId` / `VPCConnectionId`.
