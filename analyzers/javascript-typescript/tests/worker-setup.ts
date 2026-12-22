import { setImmediate } from 'node:timers/promises';
import { afterEach } from 'vitest';

// Synchronous compiler fixtures can occupy a worker for more than a minute
// across a suite. Let Vitest receive pending task acknowledgements between tests.
afterEach(async () => {
  await setImmediate();
});
