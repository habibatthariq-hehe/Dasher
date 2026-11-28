import { cleanup } from '@testing-library/react';
import { afterEach, vi } from 'vitest';

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  document.cookie = 'dasher_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/';
});
