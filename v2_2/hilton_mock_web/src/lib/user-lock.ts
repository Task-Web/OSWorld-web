const globalLocks = globalThis as typeof globalThis & {
  hotelLocks?: Map<string, Promise<void>>;
};
const locks = (globalLocks.hotelLocks ??= new Map());
export async function withUserLock<T>(id: string, fn: () => Promise<T>) {
  const previous = locks.get(id) ?? Promise.resolve();
  let release!: () => void;
  const current = new Promise<void>((r) => {
    release = r;
  });
  locks.set(id, current);
  await previous;
  try {
    return await fn();
  } finally {
    release();
    if (locks.get(id) === current) locks.delete(id);
  }
}
