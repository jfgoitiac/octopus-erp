import { describe, expect, it } from 'vitest';

import { encolarOperacionOffline } from './consejoOfflineStore';

describe('consejoOfflineStore', () => {
  it('rechaza explícitamente operaciones sin sede en vez de inventar un fallback', async () => {
    await expect(encolarOperacionOffline({
      userId: 'coord1',
      sedeId: '',
      councilId: 70,
      tipo: 'propuesta',
      payload: {},
      baseVersion: 1,
    })).rejects.toThrow('sin una sede válida');
  });
});
