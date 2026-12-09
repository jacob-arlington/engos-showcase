import type { ProjectCardSet } from '../types';

// ── Shared project metadata ───────────────────────────────────────
// Single source of truth for project names, keys, and visual identity.
// Card files and loaders should reference PROJECT_META instead of
// hardcoding projectName strings or icon names.

export interface ProjectMeta {
  name: string;        // display name used in card sets, section titles, subtitles
  icon: string;        // lucide icon name used in sidebar / navigation
  color: string;       // CSS accent color class (e.g. 'accent-blue')
}

export const PROJECT_META: Record<string, ProjectMeta> = {
  'flowline':         { name: 'FlowLine',         icon: 'Ship',        color: 'accent-blue'   },
  'insightedge':         { name: 'InsightEdge Engine',  icon: 'BrainCircuit', color: 'accent-purple' },
  'talentHub':   { name: 'SQ Talent Portal', icon: 'Users',       color: 'accent-green'  },
  'worknest':          { name: 'WorkNest',          icon: 'Building2',   color: 'accent-amber'  },
  'grantsPortal':       { name: 'GovGrants Portal',      icon: 'Globe',       color: 'accent-cyan'   },
  'erpUpgradeQ2':     { name: 'ERP Upgrade Q2',   icon: 'RefreshCw',   color: 'accent-red'    },
} as const;

/** Ordered list of project keys for iterating / building lazy-load maps */
export const PROJECT_KEYS = Object.keys(PROJECT_META) as ReadonlyArray<string>;

/** Name → key reverse lookup for dynamic imports */
export function getProjectKey(name: string): string | undefined {
  return PROJECT_KEYS.find(k => PROJECT_META[k].name === name);
}

/** Default 'All Projects' card set metadata */
export const ALL_PROJECTS_NAME = 'All Projects';

/**
 * Builds a lazy-import map for a card category folder from PROJECT_KEYS.
 * Example: buildModuleMap('./flowline') => { FlowLine: () => import('./flowline'), ... }
 * With suffix '.ba': buildModuleMap('./flowline', '.ba') => BA variant map.
 */
export function buildModuleMap(
  dirPrefix: string,
  suffix: string = '',
): Record<string, () => Promise<{ default: ProjectCardSet }>> {
  const map: Record<string, () => Promise<{ default: ProjectCardSet }>> = {};
  for (const key of PROJECT_KEYS) {
    const projectName = PROJECT_META[key].name;
    map[projectName] = () => import(/* @vite-ignore */ `${dirPrefix}/${key}${suffix}`);
  }
  return map;
}
