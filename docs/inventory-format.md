# CCO inventory format (version 1.0)

An inventory file tells CCO which resources exist and what state they are in. Billing exports show what a resource cost. Only an inventory can show that a disk is unattached or an IP address points at nothing.

Upload an inventory to `POST /api/v1/ingestions` like any billing file. CCO recognises it by the `schema_version` and `resources` keys.

**One file is a full snapshot of one account.** Resources that an earlier inventory upload listed for the same account and that this file leaves out are marked `gone`, the same way a live scan does (requirement R2.5).

## Document

```json
{
  "schema_version": "1.0",
  "provider": "aws",
  "account_id": "111111111111",
  "collected_at": "2026-12-01T00:00:00Z",
  "resources": [
    {
      "resource_id": "vol-0a1b2c3d4e5f60718",
      "resource_type": "ebs_volume",
      "region": "us-east-1",
      "name": "old-build-cache",
      "state": "available",
      "attached_to": null,
      "size_gb": 100,
      "created_at": "2026-03-02T10:00:00Z",
      "attributes": {"volume_type": "gp3"},
      "metrics": {},
      "tags": {"team": "ci"}
    }
  ]
}
```

| Field | Required | Rule |
|---|---|---|
| `schema_version` | Yes | Must be `"1.0"` |
| `provider` | Yes | `aws` or `azure` |
| `account_id` | Yes | AWS account ID or Azure subscription ID |
| `collected_at` | No | ISO 8601 time |
| `resources` | Yes | A list, which may be empty |

If one of these fields is wrong, the upload fails with HTTP 422 and a list of the problems.

## Resource

| Field | Required | Type |
|---|---|---|
| `resource_id` | Yes | AWS ID or ARN, or Azure resource ID |
| `resource_type` | Yes | One of the values below |
| `region` | No | For example `us-east-1` or `eastus` |
| `name` | No | Display name |
| `state` | No | See the table below |
| `attached_to` | No | ID of the instance or VM that uses the resource |
| `size_gb` | No | Number |
| `created_at` | No | ISO 8601 time |
| `attributes` | No | Object |
| `metrics` | No | Object |
| `tags` | No | Object of strings |

A resource with a missing or wrong field is skipped and counted as rejected. The upload response lists up to 50 rejected resources with their position in the list (starting at 1) and the reason. The other resources are still stored.

## Resource types and the fields the rules read

| `resource_type` | `state` values | `attributes` | `metrics` |
|---|---|---|---|
| `ebs_volume` | `available`, `in-use` | `volume_type`, `iops` | none |
| `elastic_ip` | `associated`, `unassociated` | `allocation_id`, `public_ip`, `association_id` | none |
| `ec2_instance` | `running`, `stopped` | `instance_type`, `stopped_since`, `attached_volume_ids`, `kept_volume_ids` (attached with `DeleteOnTermination=false`) | `cpu_avg_pct`, `cpu_max_pct`, `network_bytes_per_day`, `metric_days` |
| `ebs_snapshot` | `completed` | `source_volume_id`, `used_by_ami_ids` | none |
| `ami` | `available` | `snapshot_ids` | none |
| `load_balancer` | `active` | `type` (`application`, `network`), `healthy_target_count`, `arn` | none |
| `nat_gateway` | `available` | `allocation_ids` | `bytes_processed_window` |
| `azure_disk` | `Attached`, `Unattached`, `Reserved` | `sku`, `resource_group` | none |
| `azure_public_ip` | `associated`, `unassociated` | `ip_configuration_id`, `sku` | none |
| `azure_vm` | `running`, `stopped`, `deallocated` | `vm_size`, `resource_group` | none |
| `azure_snapshot` | `Succeeded` | `source_disk_id` | none |

## How resources are matched with billing rows

CCO turns each `resource_id` into a `resource_key` (design section 7.3):

* AWS IDs such as `vol-...` stay as they are. EC2 ARNs become the ID after the last `/`. Load balancer ARNs stay whole.
* Azure IDs are lowercased, because Azure IDs are not case-sensitive.
* For an Elastic IP, CCO also matches billing rows that name the address as `public_ip`.

## Examples

`samples/aws_inventory.json` and `samples/azure_inventory.json` are complete examples.
