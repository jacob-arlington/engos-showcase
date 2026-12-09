// Single-owner self-approval must never read like an independent review.
export const SINGLE_OWNER_SELF_APPROVAL_LABEL = 'Single-owner self-approval — no independent reviewer';

type ApprovalBasis = { self_approval_single_owner?: boolean; single_owner_self_approval?: boolean };

export const isSingleOwnerSelfApproval = (record: ApprovalBasis | null | undefined): boolean =>
  record?.self_approval_single_owner === true || record?.single_owner_self_approval === true;

export const approvalBasisLabel = (record: ApprovalBasis | null | undefined): string | null =>
  isSingleOwnerSelfApproval(record) ? SINGLE_OWNER_SELF_APPROVAL_LABEL : null;

export const approverOptionLabel = (approver: { display_name: string; role: string } & ApprovalBasis): string =>
  isSingleOwnerSelfApproval(approver)
    ? `${approver.display_name} (you) · ${SINGLE_OWNER_SELF_APPROVAL_LABEL}`
    : `${approver.display_name} · ${approver.role}`;
