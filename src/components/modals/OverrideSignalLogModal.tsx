import { GateOverridesModal } from "../release/GateOverridesModal";

export function OverrideSignalLogModal({initialTab="log",onClose}:{initialTab?:"log"|"active"|"policy";onClose:()=>void}) {
  return <GateOverridesModal initialTab={initialTab==="log"?"requests":initialTab} onClose={onClose}/>;
}
