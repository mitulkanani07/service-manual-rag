import type { Paint } from "@/lib/paint";
import type { Part } from "@/lib/places";

export type Mark = "must" | "maybe";
type Props = { serial: string; paint: Paint; marks: Partial<Record<Part, Mark>> };

const BODY =
  "M226 398 C230 378 246 364 274 358 C370 340 480 330 590 322 L722 204 L1112 204 C1170 232 1236 290 1296 320 C1400 330 1540 344 1760 360 L1760 505 C1560 535 1380 566 1200 584 C1120 592 1050 596 980 596 L560 594 C470 588 380 576 316 558 C262 542 236 520 230 488 Z";
const ENGINE =
  "M268 414 Q270 392 292 389 L508 364 Q524 363 524 379 L524 562 Q524 578 508 576 L372 558 Q292 546 274 502 Z";
const FOOT =
  "M544 376 Q544 362 558 360 L640 352 Q652 351 652 364 L652 566 Q652 580 638 580 L558 579 Q544 579 544 565 Z";
const DOOR =
  "M676 352 Q676 342 682 334 L748 232 Q756 220 770 220 L908 220 Q924 220 924 236 L910 562 Q909 578 894 578 L692 578 Q676 578 676 562 Z";
const FIN_HEIGHTS = [404, 414, 424, 434, 444, 454, 464];
const HOLES = Array.from({ length: 11 }, (_, i) => (
  <circle key={i} cx={708 + i * 18} cy="552" r="2.6" fill="var(--color-inside-1)" />
));

/** A part with a rule is red ("must") or white ("maybe"). The group of the part knows its mark. */
const PART = "group fill-inside-5 data-[mark=maybe]:fill-paper data-[mark=must]:fill-inside-must";
const INSIDE = "fill-inside-5 group-data-[mark=must]:fill-inside-must";
const PIPE =
  "fill-none stroke-inside-5 stroke-6 group-data-mark:stroke-9 group-data-[mark=maybe]:stroke-paper group-data-[mark=must]:stroke-inside-must";
const HOLE = "fill-inside-1";
const CUT = "fill-none stroke-inside-1 stroke-3";

function Cylinder({ x }: { x: number }) {
  return (
    <>
      {FIN_HEIGHTS.map((y) => (
        <path key={y} d={`M${x - 40} ${y}h80`} stroke="var(--color-inside-3)" strokeWidth="3" />
      ))}
      <rect x={x - 27} y="400" width="54" height="29" rx="9" fill="var(--color-inside-5)" />
      <rect x={x - 27} y="438" width="54" height="29" rx="9" fill="var(--color-inside-5)" />
      <path
        d={`M${x - 14} 414h28M${x - 14} 452h28`}
        stroke="var(--color-inside-3)"
        strokeWidth="3"
        strokeLinecap="round"
      />
    </>
  );
}

function Wheel({ x, y, r }: { x: number; y: number; r: number }) {
  return (
    <>
      <circle cx={x} cy={y} r={r} fill="#20261c" />
      <circle cx={x} cy={y} r={r * 0.46} fill="#8d9386" />
      <circle cx={x} cy={y} r={r * 0.16} fill="#20261c" />
    </>
  );
}

/** The cutaway drawing. 250 units are 1 metre, the nose is on the left, the ground is at y = 770.
 * Every part that a notice can talk about is a group, so the screen can mark it. */
export function PlaneDrawing({ serial, paint, marks }: Props) {
  const part = (name: Part) => ({ className: PART, "data-mark": marks[name] });

  return (
    <>
      <defs>
        <clipPath id="plane-body-shape">
          <path d={BODY} />
        </clipPath>
        <clipPath id="plane-engine-shape">
          <path d={ENGINE} />
        </clipPath>
        <clipPath id="plane-foot-shape">
          <path d={FOOT} />
        </clipPath>
        <clipPath id="plane-door-shape">
          <path d={DOOR} />
        </clipPath>
        <linearGradient id="plane-body-paint" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#fff" />
          <stop offset=".62" stopColor="#f6f6f0" />
          <stop offset="1" stopColor="#cfd2c4" />
        </linearGradient>
        <linearGradient id="plane-glass-paint" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#7f9aa0" />
          <stop offset="1" stopColor="#3f565c" />
        </linearGradient>
        <linearGradient id="plane-wing-paint" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#fff" />
          <stop offset="1" stopColor="#e4e6da" />
        </linearGradient>
      </defs>
      {/* far wing strut and far wheel */}
      <path d="M700 570 L838 200 L850 200 L716 570Z" fill="#a9ad9c" />
      <g opacity=".96">
        <Wheel x={950} y={722} r={46} />
      </g>
      {/* nose wheel */}
      <path d="M486 584 L512 586 L470 690 L450 690Z" fill="#dfe1d6" />
      <path d="M474 612l30 8M466 640l26 6" stroke="#8d9386" strokeWidth="5" />
      <Wheel x={448} y={724} r={46} />
      <path d="M374 708 C378 676 412 658 452 658 C504 658 548 690 576 728 C540 744 508 746 480 746 L406 746 C384 744 370 730 374 708Z" fill="url(#plane-body-paint)" />
      <path d="M376 722 C440 706 520 712 576 728 C540 744 508 746 480 746 L406 746 C388 745 376 735 376 722Z" fill={paint.main} />
      {/* propeller */}
      <path d="M236 432 C226 392 218 340 222 296 C224 284 236 284 240 296 C248 340 248 392 246 432Z" fill="#2a3126" />
      <path d="M236 432 C230 476 230 526 238 568 C242 580 252 580 254 568 C258 526 252 476 246 432Z" fill="#3d4537" />
      <path d="M222 296 C224 284 236 284 240 296 L242 316 L222 316Z M235 552 L256 552 L254 568 C252 580 242 580 238 568Z" fill={paint.main} />
      {/* body */}
      <path d={BODY} fill="url(#plane-body-paint)" />
      <g clipPath="url(#plane-body-shape)">
        <path d="M200 470 C420 470 560 500 760 500 C1040 500 1180 452 1300 420 C1440 398 1600 396 1760 398 L1760 364 C1600 360 1440 358 1290 380 C1160 400 1020 452 760 452 C540 452 420 424 200 424Z" fill={paint.main} transform="translate(0 82)" />
        <path d="M200 470 C420 470 560 500 760 500 C1040 500 1180 452 1300 420 C1440 398 1600 396 1760 398 L1760 386 C1600 384 1440 386 1296 410 C1176 436 1036 486 760 486 C556 486 420 458 200 458Z" fill={paint.stripe} transform="translate(0 100)" />
        <path d="M200 620 L560 594 L980 596 C1200 590 1500 548 1760 505 L1760 470 C1500 520 1240 560 980 566 L560 564 C440 558 340 536 250 500Z" fill="#1b2418" opacity=".1" />
      </g>
      <path d="M1190 256 L1190 583 M1452 338 L1452 556" stroke="#1b2418" strokeOpacity=".16" strokeWidth="2" fill="none" />
      <text x="1212" y="421" fontWeight="700" fontSize="74" fill="#1b2418" {...(serial.length > 7 && { textLength: 372, lengthAdjust: "spacingAndGlyphs" })}>{serial}</text>
      {/* spinner */}
      <path d="M150 432 C160 402 186 388 226 386 L226 480 C186 478 160 462 150 432Z" fill={paint.main} />
      <path d="M150 432 C160 462 186 478 226 480 L226 452 C190 452 166 446 150 432Z" fill="#1b2418" opacity=".22" />
      {/* glass */}
      <path d="M606 322 L718 220 L738 220 L662 330Z" fill="url(#plane-glass-paint)" />
      <path d="M640 306 L708 240 L716 240 L654 312Z" fill="#fff" opacity=".35" />
      <path d="M948 226 L1076 226 Q1086 226 1088 236 L1100 318 Q1101 330 1090 330 L950 334 Q938 334 939 322 L942 234Q943 226 948 226Z" fill="url(#plane-glass-paint)" />
      <path d="M1116 222 C1166 246 1214 288 1260 318 L1134 322 Q1124 322 1122 312Z" fill="url(#plane-glass-paint)" />
      <path d="M962 240 L1010 240 L980 322 L952 322Z" fill="#fff" opacity=".22" />
      {/* engine room */}
      <path d={ENGINE} fill="var(--color-inside-1)" />
      <g clipPath="url(#plane-engine-shape)">
        <path d="M262 480 C340 540 440 566 540 570 L540 600 L250 600Z" fill="var(--color-inside-2)" />
        <rect x="270" y="392" width="11" height="84" rx="3" fill="var(--color-inside-4)" />
        <rect x="226" y="424" width="50" height="16" fill="var(--color-inside-4)" />
        <rect x="284" y="408" width="196" height="54" rx="10" fill="var(--color-inside-4)" />
        <Cylinder x={338} />
        <Cylinder x={430} />
        <path d="M326 470 C326 500 344 506 372 506 M418 470 C418 494 410 506 388 506" fill="none" stroke="var(--color-inside-3)" strokeWidth="13" />
        <rect x="318" y="498" width="112" height="26" rx="13" fill="var(--color-inside-3)" />
        <path d="M330 511h88" stroke="var(--color-inside-4)" strokeWidth="3" />
        <path d="M352 396 C372 372 440 372 470 404 M444 396 C452 384 466 386 474 410" fill="none" stroke="var(--color-inside-4)" strokeWidth="3" />
        <rect x="478" y="414" width="26" height="22" rx="4" fill="var(--color-inside-5)" />
        <rect x="478" y="442" width="30" height="36" rx="7" fill="var(--color-inside-3)" />
        <path d="M452 530 C452 500 462 486 470 470" fill="none" stroke="var(--color-inside-4)" strokeWidth="7" />
        <g {...part("hoses")}>
          <path className={PIPE} d="M480 541 C508 541 510 512 494 474" />
        </g>
        <g {...part("servo")}>
          <rect x="428" y="526" width="50" height="28" rx="5" />
          <rect x="440" y="518" width="24" height="10" rx="2" />
          <circle cx="453" cy="540" r="7" className={HOLE} />
        </g>
        <path d="M512 396 C520 388 522 384 526 372" fill="none" stroke="var(--color-inside-5)" strokeWidth="3" />
        <g {...part("oil")}>
          <rect x="494" y="388" width="22" height="28" rx="4" />
          <rect x="499" y="414" width="12" height="10" />
          <path d="M494 398h22" className={CUT} />
        </g>
      </g>
      {/* space behind the engine */}
      <path d={FOOT} fill="var(--color-inside-1)" />
      <g clipPath="url(#plane-foot-shape)">
        <rect x="540" y="562" width="120" height="30" fill="var(--color-inside-2)" />
        <rect x="634" y="366" width="10" height="126" rx="3" fill="var(--color-inside-5)" />
        <rect x="606" y="374" width="28" height="22" rx="4" fill="var(--color-inside-3)" />
        <rect x="612" y="402" width="22" height="20" rx="4" fill="var(--color-inside-3)" />
        <g {...part("breakers")}>
          <rect x="550" y="384" width="34" height="40" rx="3" />
          <path d="M558 394h18M558 404h18M558 414h18" className={CUT} />
        </g>
        <g {...part("autopilot")}>
          <rect x="582" y="438" width="52" height="32" rx="3" />
          <path d="M590 449h26M590 459h16" className={CUT} />
        </g>
        <path d="M584 480 L576 520 M576 520 L540 566" stroke="var(--color-inside-4)" strokeWidth="8" strokeLinecap="round" fill="none" />
        <path d="M568 502 Q582 506 596 522" stroke="var(--color-inside-5)" strokeWidth="9" strokeLinecap="round" fill="none" />
        <g {...part("fuel")}>
          <path className={PIPE} d="M540 512 C560 512 556 546 580 548 L660 548" />
        </g>
      </g>
      {/* cabin */}
      <path d={DOOR} fill="var(--color-inside-1)" />
      <g clipPath="url(#plane-door-shape)">
        <path d="M850 220 L930 220 L930 420 L862 420Z" fill="var(--color-inside-2)" />
        <rect x="670" y="560" width="260" height="24" fill="var(--color-inside-2)" />
        <path d="M640 416 H716" stroke="var(--color-inside-4)" strokeWidth="7" />
        <path d="M714 388 Q726 416 714 444" stroke="var(--color-inside-5)" strokeWidth="10" fill="none" strokeLinecap="round" />
        <path d="M770 474 Q768 454 790 454 L858 460 L872 344 Q876 320 896 322 Q914 326 912 348 L894 478 Q890 498 870 498 L792 498 Q770 496 770 474Z" fill="var(--color-inside-4)" />
        <path d="M784 474 L866 480 L886 344" stroke="var(--color-inside-5)" strokeWidth="5" fill="none" strokeLinecap="round" strokeLinejoin="round" />
        <path d="M884 318 L890 282 Q892 270 904 271 Q916 273 914 286 L908 322Z" fill="var(--color-inside-4)" />
        <path d="M792 498 L782 542 M866 498 L874 542" stroke="var(--color-inside-3)" strokeWidth="8" />
        <rect x="770" y="538" width="26" height="9" rx="4" fill="var(--color-inside-5)" />
        <rect x="860" y="538" width="26" height="9" rx="4" fill="var(--color-inside-5)" />
        <g {...part("rail")}>
          <rect x="694" y="546" width="210" height="13" rx="2" />{HOLES}</g>
          <g {...part("maplight")}>
            <path className={PIPE} d="M684 470 L684 346 L742 250" />
            <rect x="690" y="306" width="24" height="26" rx="5" className={INSIDE} />
          </g>
        </g>
        {/* near strut, fitting, wing */}
        <g {...part("strut")}>
          <path d="M676 566 L802 192 L824 192 L696 566Z" className="fill-[#f4f4ee]" />
          <path d="M688 566 L814 192 L824 192 L696 566Z" fill="#1b2418" opacity=".16" />
          <circle cx="685" cy="556" r="15" className="fill-[#cfd2c4] group-data-[mark=must]:fill-inside-must" />
          <circle cx="685" cy="556" r="4.5" className={HOLE} />
        </g>
        <path d="M700 196 C716 178 820 166 920 170 C1010 174 1080 184 1128 199 L1116 208 L722 208 C708 207 698 204 700 196Z" fill="#aeb39c" />
        <path d="M682 176 C682 154 742 134 836 131 C950 128 1062 150 1150 183 L1138 189 C1010 186 860 188 722 190 C698 190 682 188 682 176Z" fill="url(#plane-wing-paint)" />
        <path d="M682 176 C682 154 742 134 836 131 L862 130.6 L850 188.6 C806 188.8 764 189.4 722 190 C698 190 682 188 682 176Z" fill={paint.main} />
        <path d="M862 130.6 L886 131 L874 188.4 L850 188.6Z" fill={paint.stripe} />
        <path d="M684 182 C760 172 1040 172 1150 183 L1138 189 C1010 186 860 188 722 190 C702 190 688 189 684 182Z" fill="#1b2418" opacity=".14" />
        {/* main wheel */}
        <path d="M868 590 L912 592 L902 668 L872 668Z" fill="#dfe1d6" />
        <Wheel x={884} y={716} r={54} />
        <path d="M798 700 C804 662 846 642 896 642 C960 642 1022 680 1064 726 C1020 744 976 746 936 746 L832 746 C808 744 794 724 798 700Z" fill="url(#plane-body-paint)" />
        <path d="M799 716 C880 696 990 704 1064 726 C1020 744 976 746 936 746 L832 746 C812 745 799 732 799 716Z" fill={paint.main} />
    </>
  );
}
