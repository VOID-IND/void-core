import { ArrowRight, Box, Braces } from "lucide-react";

export function Flow({ labels }: { labels: string[] }) {
  return <ol className="vp-flow">
    {labels.map((label, index) => <li key={label}>
      <span className="vp-flow-node">{index + 1 === labels.length ? <Box aria-hidden size={16} /> : <Braces aria-hidden size={16} />}{label}</span>
      {index + 1 < labels.length && <ArrowRight className="vp-flow-arrow" aria-hidden size={16} />}
    </li>)}
  </ol>;
}
