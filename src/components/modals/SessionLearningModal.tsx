import { DomainPatternsModal } from './DomainPatternsModal';
import { RISessionHistoryModal } from './RISessionHistoryModal';

export function SessionLearningModal({initialTab = 'insights', onClose}: {
  initialTab?: 'insights' | 'history' | 'retrain'; onClose: () => void;
}) {
  return initialTab === 'history'
    ? <RISessionHistoryModal initialMode="history" onClose={onClose} />
    : <DomainPatternsModal initialTab="patterns" onClose={onClose} />;
}
