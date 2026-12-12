// The first entry from a connection is its recommendation, not necessarily the lowest setting.
const scale = [
  ["off", "关闭"],
  ["none", "关闭"],
  ["minimal", "极低"],
  ["low", "低"],
  ["medium", "中"],
  ["high", "高"],
  ["xhigh", "极高"],
  ["max", "最高"],
  ["ultra", "Ultra"],
];
export function effortLabel(key: string) {
  return scale.find(([name]) => name === key)?.[1] ?? key;
}
export function orderedEfforts(keys: string[]) {
  const rank = (key: string) => {
    const index = scale.findIndex(([name]) => name === key);
    return index < 0 ? scale.length : index;
  };
  return [...keys].sort((a, b) => rank(a) - rank(b));
}
