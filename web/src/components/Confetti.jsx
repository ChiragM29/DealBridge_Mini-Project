// A short burst of paper pieces when a deal is won. Plain framer-motion, no extra library.
import { motion } from "framer-motion";
import { useMemo } from "react";

const COLORS = ["#E3A13B", "#0F3D33", "#1F8A5B", "#EEC173", "#3E7A68"];

export default function Confetti({ pieces = 70 }) {
  const bits = useMemo(() => Array.from({ length: pieces }, (_, i) => ({
    id: i, x: (Math.random() - 0.5) * 900, y: 260 + Math.random() * 320, r: Math.random() * 720 - 360,
    color: COLORS[i % COLORS.length], w: 6 + Math.random() * 6, delay: Math.random() * 0.25,
  })), [pieces]);
  return (
    <div aria-hidden="true" data-decoration="confetti" className="pointer-events-none absolute inset-x-0 top-0 z-20 flex justify-center overflow-visible">
      {bits.map((b) => (
        <motion.span key={b.id} className="absolute top-10 rounded-sm" style={{ width: b.w, height: b.w * 0.45, background: b.color }}
          initial={{ x: 0, y: 0, opacity: 1, rotate: 0 }} animate={{ x: b.x, y: [0, -120 - Math.random() * 80, b.y], opacity: [1, 1, 0], rotate: b.r }}
          transition={{ duration: 1.9, delay: b.delay, ease: "easeOut" }} />
      ))}
    </div>
  );
}
