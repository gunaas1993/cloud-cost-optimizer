import type { ReactNode } from 'react'
import type { Finding } from '../../api/client'
import { useFinding } from '../../api/queries'
import { Badge, LevelBadge, StatusBadge } from '../../components/Badge'
import { Drawer } from '../../components/Drawer'
import { ErrorState, Loading } from '../../components/States'
import { formatDateTime, formatMoney, humanize } from '../../lib/format'
import { RemediationPanel } from './RemediationPanel'
import { StatusActions } from './StatusActions'

/** Everything about one finding: evidence, cost, remediation, and status actions. */
export function FindingDrawer({ findingId, onClose }: { findingId: number; onClose: () => void }) {
  const finding = useFinding(findingId)
  return (
    <Drawer title={finding.data?.title ?? `Finding ${findingId}`} onClose={onClose}>
      {finding.isPending && <Loading />}
      {finding.isError && <ErrorState error={finding.error} />}
      {finding.data && <FindingDetails finding={finding.data} />}
    </Drawer>
  )
}

/** The finding's sections, top to bottom in the order an engineer acts on them. */
function FindingDetails({ finding }: { finding: Finding }) {
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap gap-2">
        <StatusBadge status={finding.status} />
        <LevelBadge level={finding.severity} label="Severity" />
        {/* High confidence is not bad news, so it does not use the severity colors. */}
        <Badge>Confidence: {finding.confidence}</Badge>
      </div>
      {finding.status_reason && <p className="text-sm text-slate-600">Status reason: {finding.status_reason}</p>}
      <Section title="Resource">
        <Facts
          facts={[
            ['Resource ID', <code key="id" className="break-all">{finding.resource_id}</code>],
            ['Name', finding.resource_name ?? '-'],
            ['Type', finding.resource_type],
            ['Provider and account', `${finding.provider} ${finding.account_id}`],
            ['Region', finding.region ?? '-'],
            ['Rule', `${finding.rule_id}: ${finding.rule_title}`],
            ['First seen', formatDateTime(finding.first_seen_at)],
            ['Last seen', formatDateTime(finding.last_seen_at)],
          ]}
        />
      </Section>
      <Section title="Cost">
        <p className="text-2xl font-semibold tabular-nums">{formatMoney(finding.monthly_cost)} / month</p>
        <p className="text-sm text-slate-600">Source: {humanize(finding.cost_source)}</p>
      </Section>
      <Section title="Evidence">
        <Facts facts={finding.evidence.map((e) => [e.label, e.value])} />
      </Section>
      <Section title="Recommended action">
        <p className="text-sm">{finding.recommended_action}</p>
      </Section>
      <Section title="Remediation">
        <RemediationPanel findingId={finding.id} />
      </Section>
      <Section title="Status">
        <StatusActions finding={finding} />
      </Section>
    </div>
  )
}

/** A titled section of the drawer. */
function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h3 className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-500">{title}</h3>
      {children}
    </section>
  )
}

/** Label and value pairs as a two-column description list. */
function Facts({ facts }: { facts: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-sm">
      {facts.map(([label, value]) => (
        <div key={label} className="contents">
          <dt className="text-slate-500">{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  )
}
