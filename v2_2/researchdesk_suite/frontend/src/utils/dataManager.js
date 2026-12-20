export const calculateStateDiff = (initial, current) => {
  const diff = {};

  if (!initial || !current) {
    return diff;
  }

  const keys = new Set([...Object.keys(initial), ...Object.keys(current)]);
  keys.forEach((key) => {
    if (JSON.stringify(initial[key]) !== JSON.stringify(current[key])) {
      diff[key] = current[key];
    }
  });

  return diff;
};
