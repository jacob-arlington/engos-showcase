interface SparklineChartProps {
  gradientId: string;
  startColor: string;
  endColor: string;
  path: string;
}

export const SparklineChart = ({ gradientId, startColor, endColor, path }: SparklineChartProps) => (
  <svg viewBox="0 0 620 100" preserveAspectRatio="none" style={{ width: "100%", height: "100%" }}>
    <defs>
      <linearGradient id={gradientId} x1="0" y1="0" x2="1" y2="0">
        <stop offset="0%" stopColor={startColor} />
        <stop offset="100%" stopColor={endColor} />
      </linearGradient>
    </defs>
    <path d={path} fill="none" stroke={`url(#${gradientId})`} strokeWidth="2.5" strokeLinecap="round" />
    <g stroke="rgba(116,136,189,.1)">
      <line x1="20" y1="5" x2="20" y2="95" />
      <line x1="120" y1="5" x2="120" y2="95" />
      <line x1="220" y1="5" x2="220" y2="95" />
      <line x1="320" y1="5" x2="320" y2="95" />
      <line x1="420" y1="5" x2="420" y2="95" />
      <line x1="520" y1="5" x2="520" y2="95" />
    </g>
  </svg>
);
