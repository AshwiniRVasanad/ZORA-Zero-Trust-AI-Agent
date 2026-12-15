import { useEffect, useRef } from "react";

interface BitColumn {
  x: number;
  y: number;
  speed: number;
  bits: { char: string; isRed: boolean }[];
}

interface MicroTag {
  x: number;
  y: number;
  speed: number;
  topCode: string;
  bottomLabel: string;
}

const MICRO_TAGS = [
  { topCode: "01", bottomLabel: "UNTRUSTED" },
  { topCode: "00", bottomLabel: "L1_STRIP" },
  { topCode: "01", bottomLabel: "ISOLATED" },
  { topCode: "10", bottomLabel: "GATE_CHK" }
];

export function StreamCanvas() {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let width = 0;
    let height = 0;
    let animId = 0;

    let columns: BitColumn[] = [];
    let tags: MicroTag[] = [];

    const setup = () => {
      width = canvas.width = window.innerWidth;
      height = canvas.height = window.innerHeight;

      const step = 46;
      const count = Math.floor(width / step);
      columns = Array.from({ length: count }, (_, i) => {
        const len = 7 + (i % 5);
        return {
          x: i * step + 22,
          y: Math.random() * height,
          speed: 0.35 + Math.random() * 0.55,
          bits: Array.from({ length: len }, (_, bitIdx) => ({
            char: Math.random() > 0.5 ? "1" : "0",
            isRed: i % 4 === 1 && (bitIdx === 2 || bitIdx === 3)
          }))
        };
      });

      tags = [
        { x: width * 0.23, y: height * 0.62, speed: 0.25, ...MICRO_TAGS[0] },
        { x: width * 0.79, y: height * 0.39, speed: 0.22, ...MICRO_TAGS[1] },
        { x: width * 0.12, y: height * 0.85, speed: 0.28, ...MICRO_TAGS[2] },
        { x: width * 0.88, y: height * 0.74, speed: 0.24, ...MICRO_TAGS[3] }
      ];
    };

    const render = () => {
      const isDark = document.documentElement.getAttribute("data-theme") !== "light";
      const cyan = isDark ? "#22D3EE" : "#0891B2";
      const danger = isDark ? "#EF4444" : "#DC2626";
      const centerX = width * 0.5;

      ctx.clearRect(0, 0, width, height);

      const glow = ctx.createRadialGradient(centerX, 240, 30, centerX, 240, 560);
      glow.addColorStop(0, isDark ? "rgba(34, 211, 238, 0.13)" : "rgba(8, 145, 178, 0.08)");
      glow.addColorStop(1, "transparent");
      ctx.fillStyle = glow;
      ctx.fillRect(0, 0, width, height);

      ctx.strokeStyle = isDark ? "rgba(34, 211, 238, 0.045)" : "rgba(8, 145, 178, 0.06)";
      ctx.lineWidth = 1;
      for (let x = 0; x < width; x += 64) {
        ctx.beginPath();
        ctx.moveTo(x, 0);
        ctx.lineTo(x, height);
        ctx.stroke();
      }
      for (let y = 0; y < height; y += 64) {
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(width, y);
        ctx.stroke();
      }

      ctx.font = "500 11px 'JetBrains Mono', monospace";
      ctx.textAlign = "center";

      for (const col of columns) {
        if (!reducedMotion) {
          col.y += col.speed;
          if (col.y > height + 180) col.y = -140;
        }

        const distFromCenter = Math.abs(col.x - centerX);
        const centerFade = Math.min(1, Math.max(0.28, distFromCenter / (width * 0.28)));

        for (let j = 0; j < col.bits.length; j++) {
          const by = col.y - j * 18;
          if (by > -20 && by < height + 20) {
            const bit = col.bits[j];
            const tailFade = 1 - j / col.bits.length;
            ctx.fillStyle = bit.isRed ? danger : cyan;
            ctx.globalAlpha =
              (bit.isRed ? (isDark ? 0.45 : 0.32) : isDark ? 0.26 : 0.16) *
              tailFade *
              centerFade;
            ctx.fillText(bit.char, col.x, by);
          }
        }
      }

      ctx.font = "600 9.5px 'JetBrains Mono', monospace";
      ctx.textAlign = "center";

      for (const tag of tags) {
        if (!reducedMotion) {
          tag.y -= tag.speed;
          if (tag.y < -40) tag.y = height + 40;
        }

        ctx.fillStyle = danger;
        ctx.globalAlpha = isDark ? 0.48 : 0.34;
        ctx.fillText(tag.topCode, tag.x, tag.y);
        ctx.fillRect(tag.x - 1.5, tag.y + 5, 3, 3);
        ctx.fillText(tag.bottomLabel, tag.x, tag.y + 18);
      }

      ctx.globalAlpha = 1;

      if (!reducedMotion) {
        animId = requestAnimationFrame(render);
      }
    };

    setup();
    render();
    window.addEventListener("resize", setup);
    return () => {
      cancelAnimationFrame(animId);
      window.removeEventListener("resize", setup);
    };
  }, []);

  return (
    <canvas
      ref={canvasRef}
      aria-hidden="true"
      style={{
        position: "fixed",
        inset: 0,
        width: "100%",
        height: "100%",
        zIndex: 0,
        pointerEvents: "none"
      }}
    />
  );
}
