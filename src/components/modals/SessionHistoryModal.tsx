import {RISessionHistoryModal} from './RISessionHistoryModal';
export function SessionHistoryModal({initialTab='log',onClose}:{initialTab?:'log'|'analytics'|'audit';onClose:()=>void}){
  return <RISessionHistoryModal initialMode={initialTab==='analytics'?'summary':initialTab==='audit'?'audit':'history'} onClose={onClose}/>;
}
