import {RISessionHistoryModal} from './RISessionHistoryModal';
export function ActiveSessionsModal({initialTab='live',onClose}:{initialTab?:'live'|'history'|'fleet';onClose:()=>void}){
  return <RISessionHistoryModal initialMode={initialTab==='live'?'active':'history'} onClose={onClose}/>;
}
