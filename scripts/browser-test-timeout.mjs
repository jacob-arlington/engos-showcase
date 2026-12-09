// Node's CLI timeout also bounds the file suite; register a separate per-case limit.
export function boundedTest(register, timeout = 45000, environment = process.env) {
  const index = environment.ENGOS_BROWSER_SHARD_INDEX;
  const count = environment.ENGOS_BROWSER_SHARD_COUNT;
  const sharded = index !== undefined || count !== undefined;
  if (sharded && (!/^[1-9]\d*$/.test(index ?? '') || !/^[1-9]\d*$/.test(count ?? '')
    || Number(index) > Number(count) || Number(count) > 16)) {
    throw new Error('Browser shards require a valid 1-based index and count (maximum 16).');
  }
  let next = 0;
  return (name, options, callback) => {
    if (sharded && next++ % Number(count) !== Number(index) - 1) return;
    return typeof options === 'function'
      ? register(name, { timeout }, options)
      : register(name, { timeout, ...options }, callback);
  };
}
