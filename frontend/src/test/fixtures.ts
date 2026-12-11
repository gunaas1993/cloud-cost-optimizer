/** API responses for tests, shaped by the generated types so they stay in step with the backend. */
import type { AnalysisRun, CostTrend, Finding, Ingestion, Meta, Page, Remediation, Rule, Scan, Summary } from '../api/client'

export const meta: Meta = {
  version: '0.1.0',
  demo_mode: true,
  api_key_required: false,
  source_types: ['aws_cur_legacy', 'aws_cur2', 'focus', 'azure_export', 'inventory'],
  max_upload_mb: 50,
  scan_regions: ['eu-north-1'],
}

export const scan: Scan = {
  id: 5,
  provider: 'aws',
  account_id: '111111111111',
  regions: ['eu-north-1'],
  status: 'succeeded',
  resources_found: 12,
  error: null,
  started_at: '2026-12-11T09:05:00Z',
  finished_at: '2026-12-11T09:05:40Z',
}

export const run: AnalysisRun = {
  id: 3,
  trigger: 'demo',
  ingestion_id: null,
  scan_id: null,
  status: 'succeeded',
  error: null,
  findings_new: 19,
  findings_resolved: 0,
  findings_open: 19,
  total_monthly_waste: '416.48',
  realized_monthly_savings: '0.00',
  started_at: '2026-12-11T09:00:00Z',
  finished_at: '2026-12-11T09:00:01Z',
}

export const finding: Finding = {
  id: 42,
  fingerprint: 'aws:111111111111:vol-0a1b2c3d4e5f60718:AWS-EBS-UNATTACHED',
  rule_id: 'AWS-EBS-UNATTACHED',
  rule_title: 'Unattached EBS volume',
  category: 'unattached_storage',
  provider: 'aws',
  account_id: '111111111111',
  region: 'us-east-1',
  resource_id: 'vol-0a1b2c3d4e5f60718',
  resource_type: 'ebs_volume',
  resource_name: 'old-build-cache',
  title: 'Unattached EBS volume old-build-cache',
  status: 'open',
  status_reason: null,
  severity: 'low',
  confidence: 'high',
  monthly_cost: '8.00',
  cost_source: 'billing',
  evidence: [
    { label: 'State', value: 'available' },
    { label: 'Cost basis', value: '8.00 USD billed over 30 days' },
  ],
  recommended_action: 'Snapshot the volume, then delete it.',
  first_seen_at: '2026-12-11T09:00:00Z',
  last_seen_at: '2026-12-11T09:00:00Z',
  resolved_at: null,
}

export const otherFinding: Finding = {
  ...finding,
  id: 43,
  fingerprint: 'aws:111111111111:nat-0a1b2c3d4e5f67890:AWS-NAT-IDLE',
  rule_id: 'AWS-NAT-IDLE',
  rule_title: 'Idle NAT gateway',
  resource_id: 'nat-0a1b2c3d4e5f67890',
  resource_type: 'nat_gateway',
  resource_name: null,
  title: 'Idle NAT gateway',
  monthly_cost: '32.41',
}

/** A single page holding all the items. */
export function page<T>(items: T[]): Page<T> {
  return { items, total: items.length, page: 1, page_size: 25 }
}

export const remediation: Remediation = {
  finding_id: 42,
  rule_id: 'AWS-EBS-UNATTACHED',
  risk: 'medium',
  reversible: false,
  blocked: false,
  blocked_reason: null,
  steps: [
    {
      order: 1,
      kind: 'precheck',
      description: 'Check the volume is still unattached.',
      cli: "aws ec2 describe-volumes --region us-east-1 --volume-ids vol-0a1b2c3d4e5f60718 --query 'Volumes[0].State' --output text",
      expect: 'available',
    },
    {
      order: 2,
      kind: 'action',
      description: 'Delete the volume.',
      cli: 'aws ec2 delete-volume --region us-east-1 --volume-id vol-0a1b2c3d4e5f60718',
      cli_dry_run: 'aws ec2 delete-volume --dry-run --region us-east-1 --volume-id vol-0a1b2c3d4e5f60718',
      sdk: "ec2.delete_volume(VolumeId='vol-0a1b2c3d4e5f60718')",
    },
  ],
  rollback: 'Create a new volume from the backup snapshot.',
  notes: ['Snapshots cost less than volumes.'],
}

export const summary: Summary = {
  currency: 'USD',
  total_monthly_waste: '416.48',
  annual_waste: '4997.76',
  open_findings: 19,
  resolved_findings: 2,
  realized_monthly_savings: '12.50',
  by_category: [{ key: 'idle_compute', monthly_cost: '223.56', count: 3 }],
  by_provider: [
    { key: 'aws', monthly_cost: '296.40', count: 14 },
    { key: 'azure', monthly_cost: '120.08', count: 5 },
  ],
  by_region: [{ key: 'us-east-1', monthly_cost: '250.00', count: 10 }],
  by_account: [{ key: '111111111111', monthly_cost: '296.40', count: 14 }],
  top_findings: [otherFinding, finding],
  last_analysis: run,
}

export const emptySummary: Summary = {
  ...summary,
  total_monthly_waste: '0.00',
  annual_waste: '0.00',
  open_findings: 0,
  resolved_findings: 0,
  realized_monthly_savings: '0.00',
  by_category: [],
  by_provider: [],
  by_region: [],
  by_account: [],
  top_findings: [],
  last_analysis: null,
}

export const trend: CostTrend = {
  group_by: 'service',
  points: [
    { date: '2026-11-02', key: 'AmazonEC2', cost: '10.00' },
    { date: '2026-11-01', key: 'AmazonEC2', cost: '9.00' },
    { date: '2026-11-01', key: 'AWSELB', cost: '0.54' },
  ],
}

export const rule: Rule = {
  id: 'AWS-EBS-UNATTACHED',
  provider: 'aws',
  resource_type: 'ebs_volume',
  title: 'Unattached EBS volume',
  description: 'A volume in the available state, attached to nothing.',
  category: 'unattached_storage',
  needs: 'inventory',
  confidence: 'high',
  recommended_action: 'Snapshot, then delete.',
  thresholds: { min_age_days: 7 },
  enabled: true,
  open_findings: 3,
}

export const ingestion: Ingestion = {
  id: 7,
  filename: 'aws_cur2_2026-11.csv.gz',
  source_type: 'aws_cur2',
  provider: 'aws',
  status: 'completed_with_errors',
  rows_total: 120,
  rows_ingested: 118,
  rows_rejected: 2,
  errors_sample: [{ row: 5, reason: 'unsupported currency: EUR' }],
  period_start: '2026-11-01T00:00:00Z',
  period_end: '2026-12-01T00:00:00Z',
  sha256: 'abc',
  created_at: '2026-12-11T09:00:00Z',
  analysis_run_id: 3,
}
