import { ModalShell } from '../ui/ModalShell';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useAppStore } from '../../store';

export function PermissionMatrixDialog({rules,onClose}:{rules:Array<{label:string;value:string}>;onClose:()=>void}) {
  const {currentProjectId}=useAppStore();
  const {active,dialogRef}=useScopedDialog(currentProjectId,onClose);
  if (!active) return null;
  return <section ref={dialogRef} role="dialog" aria-modal="true" aria-label="Current API role policy" tabIndex={-1} data-api-live-action="true" style={{position:'fixed',inset:0,zIndex:1000}}>
    <ModalShell title="Current API role policy" tabs={[]} activeTab="" onTabChange={()=>{}} onClose={onClose}>
      <p>{rules.length} guarded API actions from the current server authorization rules.</p>
      <p>This is policy visibility, not a completed permissions audit or a security certification. Session timeout, IP allowlist, MFA and SSO controls remain unverified.</p>
      <table className="dm-table"><caption>Current API role policy</caption><thead><tr><th scope="col">Action</th><th scope="col">Allowed roles</th></tr></thead><tbody>
        {rules.map(rule=><tr key={rule.label}><th scope="row">{rule.label.replace(/^Permission: /,'')}</th><td>{rule.value}</td></tr>)}
      </tbody></table>
      <p>This view is read-only and does not change user roles or permissions.</p>
    </ModalShell>
  </section>;
}
