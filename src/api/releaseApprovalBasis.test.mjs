import assert from 'node:assert/strict';
import test from 'node:test';
import {
  SINGLE_OWNER_SELF_APPROVAL_LABEL,
  approvalBasisLabel,
  approverOptionLabel,
} from './releaseApprovalBasis.ts';

test('single-owner self-approval is always labelled as having no independent reviewer', () => {
  assert.equal(SINGLE_OWNER_SELF_APPROVAL_LABEL, 'Single-owner self-approval — no independent reviewer');
  assert.equal(approvalBasisLabel({ self_approval_single_owner: true }), SINGLE_OWNER_SELF_APPROVAL_LABEL);
  assert.equal(approvalBasisLabel({ single_owner_self_approval: true }), SINGLE_OWNER_SELF_APPROVAL_LABEL);
  assert.equal(
    approverOptionLabel({ display_name: 'Jacob', role: 'Admin', self_approval_single_owner: true }),
    'Jacob (you) · Single-owner self-approval — no independent reviewer',
  );
});

test('independent approvals keep the normal approver label', () => {
  assert.equal(approvalBasisLabel({ self_approval_single_owner: false }), null);
  assert.equal(approvalBasisLabel(undefined), null);
  assert.equal(approverOptionLabel({ display_name: 'CAB Approver', role: 'Stakeholder' }), 'CAB Approver · Stakeholder');
});
