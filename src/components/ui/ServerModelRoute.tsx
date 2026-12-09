import React, { useEffect, useState } from 'react';
import { apiRequest } from '../../api/client';

type ModelRoute = { provider: string | null; model: string | null; configured: boolean };

export const ServerModelRoute: React.FC = () => {
  const [route, setRoute] = useState<ModelRoute | null>(null);
  const [status, setStatus] = useState<'loading' | 'ready' | 'unavailable'>('loading');

  useEffect(() => {
    let active = true;
    setRoute(null);
    setStatus('loading');
    apiRequest<unknown>('/model-route', { cache: 'no-store' }).then(value => {
      if (!active) return;
      if (!value || typeof value !== 'object') throw new Error('Invalid model route');
      const data = value as Record<string, unknown>;
      if (typeof data.configured !== 'boolean'
          || !(data.provider === null || typeof data.provider === 'string')
          || !(data.model === null || typeof data.model === 'string')) throw new Error('Invalid model route');
      setRoute({ provider: data.provider, model: data.model, configured: data.configured });
      setStatus('ready');
    }).catch(() => { if (active) setStatus('unavailable'); });
    return () => { active = false; };
  }, []);

  if (status === 'loading') return <span role="status">Loading AI model route...</span>;
  if (status === 'unavailable') return <span role="status">AI model route unavailable. Ask an EngOS administrator to check the server.</span>;
  if (!route?.provider || !route.model) return <span role="status">AI model route not configured.</span>;
  return <span role="status">{route.provider} · {route.model}{!route.configured && ' · configuration incomplete'}</span>;
};
