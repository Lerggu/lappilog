/**
 * Esittelysivun (/esittely) isometrinen hirsimökki-kuvitus. Puhdas SVG, piirretään koodilla parametreista
 * (ristinurkat, hirsikerrat, harjakatto lumineen). Koriste, ei teknistä geometriaa: oikea malli tulee laskentamoottorista.
 */
const C30 = Math.cos(Math.PI / 6);
const S30 = 0.5;
type P = [number, number, number];

function iso([x, y, z]: P): [number, number] {
  return [(x - y) * C30, (x + y) * S30 - z];
}
function pts(ps: P[]): string {
  return ps.map((p) => iso(p).map((v) => v.toFixed(2)).join(",")).join(" ");
}

export default function CabinIllustration({ className }: { className?: string }) {
  const W = 220; // x (pitkä sivu)
  const D = 150; // y (pääty)
  const n = 9; // hirsikerrat
  const h = 15; // kerroskorkeus
  const H = n * h;
  const e = 12; // nurkan ylitys
  const R = 70; // harjan korkeus seinän yläpinnasta
  const o = 16; // räystäs

  const logs: React.ReactNode[] = [];
  for (let i = 0; i < n; i++) {
    const z0 = i * h;
    const z1 = z0 + h - 1.2;
    const longOnTop = i % 2 === 0;
    const front = (ext: boolean) => (
      <g key={`f${i}`}>
        <polygon points={pts([[ext ? -e : 0, D, z0], [ext ? W + e : W, D, z0], [ext ? W + e : W, D, z1], [ext ? -e : 0, D, z1]])}
          fill={i % 2 ? "#b9773f" : "#c4834a"} />
        <polyline points={pts([[ext ? -e : 0, D, z1], [ext ? W + e : W, D, z1]])} stroke="#e0a56c" strokeWidth={1.2} fill="none" />
        {ext && <polygon points={pts([[W + e, D, z0], [W + e, D - 13, z0], [W + e, D - 13, z1], [W + e, D, z1]])} fill="#e6b583" />}
      </g>
    );
    const side = (ext: boolean) => (
      <g key={`s${i}`}>
        <polygon points={pts([[W, ext ? -e : 0, z0], [W, ext ? D + e : D, z0], [W, ext ? D + e : D, z1], [W, ext ? -e : 0, z1]])}
          fill={i % 2 ? "#8a542c" : "#955c31"} />
        <polyline points={pts([[W, ext ? -e : 0, z1], [W, ext ? D + e : D, z1]])} stroke="#b07444" strokeWidth={1} fill="none" />
        {ext && <polygon points={pts([[W, D + e, z0], [W - 13, D + e, z0], [W - 13, D + e, z1], [W, D + e, z1]])} fill="#e6b583" />}
      </g>
    );
    logs.push(longOnTop ? [side(false), front(true)] : [front(false), side(true)]);
  }

  // päätykolmio (x = W) hirsikerroksina, leikattuna kolmioon
  const gableCourses: React.ReactNode[] = [];
  for (let z = H; z < H + R; z += h) {
    gableCourses.push(
      <polygon key={z} points={pts([[W, -2, z], [W, D + 2, z], [W, D + 2, z + h - 1.2], [W, -2, z + h - 1.2]])}
        fill={((z - H) / h) % 2 ? "#8a542c" : "#955c31"} />,
    );
  }
  const gable = pts([[W, 0, H], [W, D, H], [W, D / 2, H + R]]);
  const drop = (o / (D / 2)) * R;

  return (
    <svg viewBox="-190 -270 430 470" className={className} role="img" aria-label="Kuvitus: hirsimökki lumisella harjakatolla">
      <defs>
        <clipPath id="gableClip"><polygon points={gable} /></clipPath>
        <linearGradient id="snow" x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor="#ffffff" />
          <stop offset="1" stopColor="#dfe7ee" />
        </linearGradient>
      </defs>
      <ellipse cx={iso([W / 2, D / 2, 0])[0] + 8} cy={iso([W / 2, D / 2, 0])[1] + 30} rx={210} ry={70} fill="#000" opacity={0.18} />
      {/* takareunan katon pääty (näkyy vasemmalla) */}
      {logs}
      <g clipPath="url(#gableClip)">{gableCourses}</g>
      {/* ovi ja ikkunat */}
      <polygon points={pts([[60, D, 0], [92, D, 0], [92, D, 84], [60, D, 84]])} fill="#3b2416" />
      <polygon points={pts([[64, D, 4], [88, D, 4], [88, D, 80], [64, D, 80]])} fill="#5a3722" />
      <polygon points={pts([[130, D, 42], [180, D, 42], [180, D, 92], [130, D, 92]])} fill="#f6f1e7" />
      <polygon points={pts([[134, D, 46], [176, D, 46], [176, D, 88], [134, D, 88]])} fill="#ffd88a" />
      <polyline points={pts([[155, D, 46], [155, D, 88]])} stroke="#f6f1e7" strokeWidth={3} />
      <polygon points={pts([[W, 50, 46], [W, 100, 46], [W, 100, 92], [W, 50, 92]])} fill="#d9cdb8" />
      <polygon points={pts([[W, 54, 50], [W, 96, 50], [W, 96, 88], [W, 54, 88]])} fill="#e9b45f" />
      {/* savupiippu */}
      <polygon points={pts([[60, D / 2 - 10, H + 40], [76, D / 2 - 10, H + 40], [76, D / 2 - 10, H + R + 34], [60, D / 2 - 10, H + R + 34]])} fill="#4a4d4f" />
      <polygon points={pts([[76, D / 2 - 10, H + 40], [76, D / 2 + 6, H + 40], [76, D / 2 + 6, H + R + 34], [76, D / 2 - 10, H + R + 34]])} fill="#33363a" />
      {/* katto: etulappe lumella + räystäs */}
      <polygon points={pts([[-o, D + o, H - drop], [W + o, D + o, H - drop], [W + o, D / 2, H + R], [-o, D / 2, H + R]])} fill="url(#snow)" />
      <polygon points={pts([[-o, D + o, H - drop], [W + o, D + o, H - drop], [W + o, D + o, H - drop - 6], [-o, D + o, H - drop - 6]])} fill="#2a2e2d" />
      <polygon points={pts([[W + o, D + o, H - drop], [W + o, D / 2, H + R], [W + o, D / 2, H + R - 6], [W + o, D + o, H - drop - 6]])} fill="#1d201f" />
      <polygon points={pts([[W + o, D / 2, H + R], [W + o, -o, H - drop], [W + o, -o, H - drop - 6], [W + o, D / 2, H + R - 6]])} fill="#1d201f" />
      <polygon points={pts([[W + o - 2, D / 2, H + R], [W + o - 2, -o, H - drop], [W + o - 6, -o, H - drop], [W + o - 6, D / 2, H + R]])} fill="#eef3f7" />
      <polyline points={pts([[-o, D / 2, H + R], [W + o, D / 2, H + R]])} stroke="#ffffff" strokeWidth={2} />
      {/* savua */}
      {[0, 1, 2].map((k) => {
        const [cx, cy] = iso([68, D / 2 - 2, H + R + 50 + k * 22]);
        return <circle key={k} cx={cx - k * 10} cy={cy} r={7 + k * 4} fill="#fff" opacity={0.35 - k * 0.09} />;
      })}
    </svg>
  );
}
