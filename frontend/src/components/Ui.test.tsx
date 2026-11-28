import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { DiffBlock, PreviewBlock } from './Ui';
import type { ConfigDiff } from '../types';

const injected = '<script>window.__pwned = true</script><img src=x onerror="window.__pwned=true">';

describe('safe configuration rendering', () => {
  it('renders preview content as inert text', () => {
    const { container } = render(<PreviewBlock content={`www 3600 IN A ${injected}`} />);

    expect(screen.getByText(new RegExp('window.__pwned'))).toBeTruthy();
    expect(container.querySelector('script')).toBeNull();
    expect(container.querySelector('img')).toBeNull();
    expect((window as unknown as { __pwned?: boolean }).__pwned).toBeUndefined();
  });

  it('renders diff lines as inert text and shows change counts', () => {
    const diff: ConfigDiff = {
      lines: [
        { kind: 'header', text: '--- current', old_line: null, new_line: null },
        { kind: 'add', text: `www 3600 IN A ${injected}`, old_line: null, new_line: 3 },
      ],
      added: 1,
      removed: 0,
      truncated: false,
    };
    const { container } = render(<DiffBlock diff={diff} />);

    expect(screen.getByText(/1 added · 0 removed/)).toBeTruthy();
    expect(screen.getByText(new RegExp('window.__pwned'))).toBeTruthy();
    expect(container.querySelector('script')).toBeNull();
    expect(container.querySelector('img')).toBeNull();
    expect((window as unknown as { __pwned?: boolean }).__pwned).toBeUndefined();
  });

  it('reports when a diff was truncated', () => {
    render(<DiffBlock diff={{ lines: [], added: 2, removed: 1, truncated: true }} />);

    expect(screen.getByText(/2 added · 1 removed · diff truncated/)).toBeTruthy();
  });
});
