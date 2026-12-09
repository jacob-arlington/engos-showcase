/**
 * Shared action-key normalizer for per-project card actions.
 *
 * Per-project cards use prefixes like `fba-`, `seba-`, `urba-`, `sqtpba-`,
 * `govgrantsba-`, `erpba-` which don't match the `ba-` prefix expected by
 * modal handlers.  This function strips the prefix and maps known
 * variant action names to their canonical handler keys.
 */
export function normalizeActionKey(key: string): string {
  // Step 1: strip per-project prefix → canonical `ba-`
  const canonical = key.replace(
    /^(fba-|seba-|urba-|sqtpba-|govgrantsba-|erpba-|flowline-|insightedge-engine-|sq-talent-portal-|worknest-|govgrants-portal-|erp-upgrade-q2-)/,
    'ba-',
  );

  // Step 2: map variant action names to handler-expected keys
  const variantMap: Record<string, string> = {
    'ba-conflict-radar--resolve':            'ba-conflict-radar--resolve-all',
    'ba-conflict-radar--explore-graph':      'dependency-graph-explore',
    'ba-bdd-review--browse':                 'ba-bdd-scenarios--browse',
    'ba-bdd-review--generate':               'ba-bdd-scenarios--generate',
    'ba-compliance-tags--tag-missing':       'ba-compliance-tags--tag-all',
    'ba-domain-rules--browse':               'domain-patterns-browse',
    'ba-domain-rules--validate':             'domain-patterns-validate',
    'ba-meeting-intel--analyse':             'meeting-intel-analyse',
    'ba-meeting-intel--upload':              'meeting-intel-upload',
    'ba-stakeholder-alignment--send-reminder':  'stakeholder-send-reminder',
    'ba-stakeholder-alignment--schedule-review': 'stakeholder-schedule-review',
  };

  return variantMap[canonical] ?? canonical;
}