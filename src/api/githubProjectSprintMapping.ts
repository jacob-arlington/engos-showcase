// Explicit GitHub Projects (v2) sprint mapping chosen during onboarding.
// Field and option IDs come from the discovered project; nothing is guessed from names.

export const GITHUB_PROJECT_SPRINT_MAPPING_KEY = '_engos_github_project_sprint_mapping';

export type GitHubProjectEstimateUnit = '' | 'SP' | 'Effort' | 'Size';

export type GitHubProjectSprintMapping = {
  iteration_field_id: string;
  status_field_id: string;
  done_option_ids: string[];
  in_progress_option_ids: string[];
  not_started_option_ids: string[];
  blocked_option_ids: string[];
  estimate_field_id: string;
  estimate_unit: GitHubProjectEstimateUnit;
};

export type GitHubProjectStatusCategory = '' | 'not_started' | 'in_progress' | 'blocked' | 'done';

type NamedField = { id: string; name: string };
export type GitHubProjectFields = {
  iteration: NamedField[];
  single_select: Array<NamedField & { options: NamedField[] }>;
  number: NamedField[];
};

const CATEGORY_KEYS: Record<Exclude<GitHubProjectStatusCategory, ''>, keyof GitHubProjectSprintMapping> = {
  not_started: 'not_started_option_ids',
  in_progress: 'in_progress_option_ids',
  blocked: 'blocked_option_ids',
  done: 'done_option_ids',
};

export const GITHUB_PROJECT_STATUS_CATEGORIES: Array<{ value: GitHubProjectStatusCategory; label: string }> = [
  { value: '', label: 'Not mapped' },
  { value: 'not_started', label: 'Not started' },
  { value: 'in_progress', label: 'In progress' },
  { value: 'blocked', label: 'Blocked' },
  { value: 'done', label: 'Done' },
];

export const GITHUB_PROJECT_ESTIMATE_UNITS: Array<{ value: Exclude<GitHubProjectEstimateUnit, ''>; label: string }> = [
  { value: 'SP', label: 'Story Points' },
  { value: 'Effort', label: 'Effort' },
  { value: 'Size', label: 'Size' },
];

export const emptyGitHubProjectSprintMapping = (): GitHubProjectSprintMapping => ({
  iteration_field_id: '',
  status_field_id: '',
  done_option_ids: [],
  in_progress_option_ids: [],
  not_started_option_ids: [],
  blocked_option_ids: [],
  estimate_field_id: '',
  estimate_unit: '',
});

const isRecord = (value: unknown): value is Record<string, unknown> =>
  !!value && typeof value === 'object' && !Array.isArray(value);

const namedFields = (value: unknown): NamedField[] => Array.isArray(value)
  ? value.filter((item): item is NamedField => isRecord(item) && typeof item.id === 'string' && typeof item.name === 'string')
    .map(item => ({ id: item.id, name: item.name }))
  : [];

export const githubProjectFieldsFromMetadata = (metadata: unknown): GitHubProjectFields => {
  const fields = isRecord(metadata) && isRecord(metadata.fields) ? metadata.fields : {};
  const singleSelect = Array.isArray(fields.single_select)
    ? fields.single_select.filter(isRecord).filter(field => typeof field.id === 'string' && typeof field.name === 'string')
      .map(field => ({ id: field.id as string, name: field.name as string, options: namedFields(field.options) }))
    : [];
  return { iteration: namedFields(fields.iteration), single_select: singleSelect, number: namedFields(fields.number) };
};

const idList = (value: unknown): string[] => Array.isArray(value)
  ? value.filter((item): item is string => typeof item === 'string')
  : [];

export const githubProjectSprintMappingFromMetadata = (metadata: unknown): GitHubProjectSprintMapping => {
  const raw = isRecord(metadata) ? metadata[GITHUB_PROJECT_SPRINT_MAPPING_KEY] : undefined;
  if (!isRecord(raw)) return emptyGitHubProjectSprintMapping();
  const unit = raw.estimate_unit;
  return {
    iteration_field_id: typeof raw.iteration_field_id === 'string' ? raw.iteration_field_id : '',
    status_field_id: typeof raw.status_field_id === 'string' ? raw.status_field_id : '',
    done_option_ids: idList(raw.done_option_ids),
    in_progress_option_ids: idList(raw.in_progress_option_ids),
    not_started_option_ids: idList(raw.not_started_option_ids),
    blocked_option_ids: idList(raw.blocked_option_ids),
    estimate_field_id: typeof raw.estimate_field_id === 'string' ? raw.estimate_field_id : '',
    estimate_unit: unit === 'SP' || unit === 'Effort' || unit === 'Size' ? unit : '',
  };
};

export const githubProjectStatusCategory = (
  mapping: GitHubProjectSprintMapping,
  optionId: string,
): GitHubProjectStatusCategory => {
  for (const [category, key] of Object.entries(CATEGORY_KEYS) as Array<[Exclude<GitHubProjectStatusCategory, ''>, keyof GitHubProjectSprintMapping]>) {
    if ((mapping[key] as string[]).includes(optionId)) return category;
  }
  return '';
};

export const withGitHubProjectStatusCategory = (
  mapping: GitHubProjectSprintMapping,
  optionId: string,
  category: GitHubProjectStatusCategory,
): GitHubProjectSprintMapping => {
  const next = { ...mapping };
  for (const key of Object.values(CATEGORY_KEYS)) {
    (next[key] as string[]) = (mapping[key] as string[]).filter(id => id !== optionId);
  }
  if (category) {
    const key = CATEGORY_KEYS[category];
    (next[key] as string[]) = [...(next[key] as string[]), optionId];
  }
  return next;
};

// Changing the Status field invalidates option mappings from the previous field.
export const withGitHubProjectStatusField = (
  mapping: GitHubProjectSprintMapping,
  statusFieldId: string,
): GitHubProjectSprintMapping => statusFieldId === mapping.status_field_id
  ? mapping
  : { ...mapping, status_field_id: statusFieldId, done_option_ids: [], in_progress_option_ids: [], not_started_option_ids: [], blocked_option_ids: [] };

export const githubProjectSprintMappingError = (
  mapping: GitHubProjectSprintMapping,
  fields: GitHubProjectFields,
  projectName: string,
): string | null => {
  if (!fields.iteration.some(field => field.id === mapping.iteration_field_id)) {
    return fields.iteration.length
      ? `Choose the Iteration field that defines sprints for ${projectName}.`
      : `${projectName} has no Iteration field; add one in GitHub (Project settings → New field → Iteration), refresh, then map it.`;
  }
  const statusField = fields.single_select.find(field => field.id === mapping.status_field_id);
  if (!statusField) return `Choose the single-select Status field for ${projectName}.`;
  const optionIds = new Set(statusField.options.map(option => option.id));
  const mapped = [
    ...mapping.done_option_ids, ...mapping.in_progress_option_ids,
    ...mapping.not_started_option_ids, ...mapping.blocked_option_ids,
  ];
  if (mapped.some(id => !optionIds.has(id))) return `Re-map the Status options for ${projectName}; some no longer exist.`;
  if (new Set(mapped).size !== mapped.length) return `Map each Status option of ${projectName} to only one category.`;
  if (!mapping.done_option_ids.length) return `Map at least one Status option of ${projectName} as Done.`;
  if (mapping.estimate_field_id) {
    if (!fields.number.some(field => field.id === mapping.estimate_field_id)) return `Choose a number field for ${projectName} estimates, or none to count items.`;
    if (!mapping.estimate_unit) return `Choose whether the ${projectName} estimate field records Story Points, Effort, or Size.`;
  }
  return null;
};

export const githubProjectSprintMappingPayload = (mapping: GitHubProjectSprintMapping): GitHubProjectSprintMapping => ({
  ...mapping,
  estimate_unit: mapping.estimate_field_id ? mapping.estimate_unit : '',
});
