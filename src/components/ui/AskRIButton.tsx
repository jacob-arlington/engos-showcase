import React from 'react';
import { Sparkles } from 'lucide-react';
import { useAppStore } from '../../store';
import { useCardSeeds } from './ApiSeedSurface';
import { cardChatContext } from './cardChatContext';

interface AskRIButtonProps {
  title: string;
  cardId?: string;
  generated?: boolean;
  subtitle?: string;
  metric?: string;
  context?: string;
  className?: string;
  style?: React.CSSProperties;
}

export const AskRIButton: React.FC<AskRIButtonProps> = ({
  title, cardId, generated,
  className = 'low-btn',
  style,
}) => {
  const { setChatOverride, setChatHidden, currentWorkspace, currentProject, currentEnvironment } = useAppStore();
  const seeds = useCardSeeds();

  const handleClick = () => {
    const card = seeds?.status === 'ready' ? (cardId ? seeds.cards[cardId] : seeds.cardsByTitle[title]) : undefined;
    setChatOverride(cardChatContext(title, card, seeds?.status ?? 'no mapped evidence', `${currentWorkspace} / ${currentProject} / ${currentEnvironment}`));
    setChatHidden(false);
  };

  return (
    <button className={className} style={style} onClick={handleClick} aria-label="Ask RI" data-card-ask-ri={generated ? 'generated' : undefined}>
      <Sparkles size={13} />
      <span className="btn-label">Ask RI</span>
    </button>
  );
};
