// Logo eines Assets im runden Feld. Bis es geladen ist, und wenn es keins gibt, steht das Kürzel da.
import { useState } from 'react';
import { token } from '../features/home/model';

export function AssetLogo({ symbol, name }: { symbol: string; name: string }) {
  const [state, setState] = useState<'loading' | 'ready' | 'missing'>('loading');
  return (
    <span className="token" aria-hidden="true">
      {state !== 'ready' && token(symbol, name)}
      {state !== 'missing' && symbol !== '-' && (
        <img src={`/api/v1/me/assets/logo?symbol=${encodeURIComponent(symbol)}`} alt="" decoding="async"
          onLoad={() => setState('ready')} onError={() => setState('missing')} />
      )}
    </span>
  );
}
