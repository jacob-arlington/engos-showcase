import { DomainPatternsModal } from './DomainPatternsModal';

// Saved rule proposals are available; an automatically trained knowledge base is not.
export function KnowledgeBaseModal({onClose}: {onClose: () => void}) {
  return <DomainPatternsModal initialTab="patterns" onClose={onClose} />;
}
