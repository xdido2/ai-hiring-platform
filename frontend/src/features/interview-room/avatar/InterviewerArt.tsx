import { forwardRef } from "react";

/**
 * The illustrated interviewer, framed like a webcam: chest up, a soft room
 * behind. Flat shapes in the app palette, no outlines. Every animated part
 * carries a `data-part` so the driver (illustrated.ts) can find it; the
 * markup itself is static and renders the resting pose.
 *
 * ViewBox is 16:9 (800x450). Hands sit below the frame at rest and rise
 * into it while speaking, the way people gesture on a video call.
 */

const C = {
  wall: "#efe2df",
  wallLow: "#e9d9d5",
  window: "#f7efed",
  windowFrame: "#e6d4d0",
  pot: "#c9919a",
  potShade: "#b67f88",
  leaf: "#9aa67a",
  leafDeep: "#7f8b62",
  blazer: "#8b9671",
  blazerShade: "#78835f",
  top: "#f3dfe1",
  sleeve: "#7f8a65",
  sleeveLight: "#929d77",
  skin: "#e3b9a0",
  skinShade: "#d19f86",
  blush: "#e3958f",
  hair: "#3f2d2a",
  hairLight: "#56403b",
  ink: "#2f2426",
  frame: "#5b4a4c",
  lip: "#b56a6d",
  mouth: "#6b3438",
  teeth: "#fbf6f3",
};

function Hand({ part, side }: { part: string; side: "left" | "right" }) {
  // Local coordinates: the elbow is the origin, the forearm points up (-y).
  // The thumb sits on the inner side, towards the body's centre.
  const thumbX = side === "left" ? 18 : -18;
  const thumbRot = side === "left" ? 32 : -32;
  return (
    <g data-part={part}>
      <rect x={-24} y={-152} width={48} height={190} rx={22} fill={C.sleeve} />
      <rect x={side === "left" ? -16 : 4} y={-140} width={12} height={170} rx={6} fill={C.sleeveLight} opacity={0.55} />
      <rect x={-20} y={-163} width={40} height={17} rx={7} fill={C.top} />
      <g>
        <ellipse cx={0} cy={-184} rx={21} ry={25} fill={C.skin} />
        <rect x={-19} y={-226} width={9} height={30} rx={4.5} fill={C.skin} />
        <rect x={-8.5} y={-232} width={9} height={36} rx={4.5} fill={C.skin} />
        <rect x={2} y={-230} width={9} height={34} rx={4.5} fill={C.skin} />
        <rect x={12} y={-222} width={8.5} height={27} rx={4.25} fill={C.skin} />
        <rect
          x={thumbX - 5}
          y={-214}
          width={10}
          height={30}
          rx={5}
          fill={C.skin}
          transform={`rotate(${thumbRot} ${thumbX} -186)`}
        />
        <ellipse cx={0} cy={-176} rx={12} ry={9} fill={C.skinShade} opacity={0.35} />
      </g>
    </g>
  );
}

export const InterviewerArt = forwardRef<SVGSVGElement, { className?: string; title: string }>(
  function InterviewerArt({ className, title }, ref) {
    return (
      <svg
        ref={ref}
        viewBox="0 0 800 450"
        preserveAspectRatio="xMidYMid slice"
        className={className}
        role="img"
        aria-label={title}
      >
        {/* Room: wall, a window's soft light, a plant. Kept quiet. */}
        <rect width={800} height={450} fill={C.wall} />
        <rect y={300} width={800} height={150} fill={C.wallLow} />
        <g data-part="window">
          <rect x={78} y={54} width={176} height={208} rx={14} fill={C.window} />
          <rect x={163} y={54} width={6} height={208} fill={C.windowFrame} />
          <rect x={78} y={150} width={176} height={6} fill={C.windowFrame} />
        </g>
        <g data-part="plant" transform="translate(648 0)">
          <path d="M-6 330 C-40 290 -52 250 -34 214 C-18 246 -10 286 -6 330Z" fill={C.leafDeep} />
          <path d="M2 330 C10 280 34 246 66 236 C58 276 34 308 2 330Z" fill={C.leaf} />
          <path d="M0 330 C-8 270 0 222 24 186 C34 230 24 286 0 330Z" fill={C.leaf} />
          <path d="M-4 330 C-30 300 -64 296 -84 306 C-62 326 -30 334 -4 330Z" fill={C.leaf} />
          <path d="M-38 326 L38 326 L30 404 Q0 414 -30 404Z" fill={C.pot} />
          <rect x={-42} y={318} width={84} height={14} rx={5} fill={C.potShade} />
        </g>

        <g transform="translate(400 450) scale(1.1) translate(-400 -450)">
        {/* Breathing moves the whole figure a pixel or two. */}
        <g data-part="body">
          <g data-part="hair-back">
            <path
              d="M334 178 C330 118 362 88 400 88 C438 88 470 118 466 178 L470 264 C470 276 452 280 444 270 L444 200 L356 200 L356 270 C348 280 330 276 330 264Z"
              fill={C.hair}
            />
          </g>

          <path d="M382 244 L382 304 Q400 314 418 304 L418 244Z" fill={C.skin} />
          <path d="M382 252 Q400 274 418 252 L418 266 Q400 286 382 266Z" fill={C.skinShade} opacity={0.7} />

          <path
            d="M228 450 C232 380 256 338 314 322 C344 313 364 306 380 298 L420 298 C436 306 456 313 486 322 C544 338 568 380 572 450Z"
            fill={C.blazer}
          />
          <path d="M376 300 L400 352 L424 300 L430 450 L370 450Z" fill={C.top} />
          <path d="M383 298 L400 332 L417 298Z" fill={C.skin} />
          <path d="M372 299 L398 362 L380 374 L350 320Z" fill={C.blazerShade} />
          <path d="M428 299 L402 362 L420 374 L450 320Z" fill={C.blazerShade} />

          {/* Head pivots at the neck: tilt, nod, micro-motion. */}
          <g data-part="head">
            <ellipse cx={347} cy={200} rx={9} ry={14} fill={C.skinShade} />
            <ellipse cx={453} cy={200} rx={9} ry={14} fill={C.skinShade} />
            <path d="M346 190 C346 140 371 114 400 114 C429 114 454 140 454 190 C454 233 432 264 400 264 C368 264 346 233 346 190Z" fill={C.skin} />
            <path d="M366 250 C380 262 420 262 434 250 C424 262 412 266 400 266 C388 266 376 262 366 250Z" fill={C.skinShade} opacity={0.5} />
            <path
              d="M345 172 C345 128 372 104 405 104 C438 104 458 128 456 164 C442 142 420 133 394 137 C372 141 356 154 345 172Z"
              fill={C.hair}
            />
            <path d="M398 108 C424 108 446 122 452 146 C438 130 420 124 400 124Z" fill={C.hairLight} opacity={0.6} />

            <ellipse cx={368} cy={227} rx={12} ry={7} fill={C.blush} opacity={0.32} />
            <ellipse cx={432} cy={227} rx={12} ry={7} fill={C.blush} opacity={0.32} />

            <g data-part="brows" stroke={C.hair} strokeWidth={4.5} strokeLinecap="round" fill="none">
              <path data-part="brow-left" d="M365 172 Q377 165 390 170" />
              <path data-part="brow-right" d="M410 170 Q423 165 435 172" />
            </g>

            <g data-part="eyes" fill={C.ink}>
              <ellipse data-part="eye-left" cx={379} cy={193} rx={5.5} ry={7} />
              <ellipse data-part="eye-right" cx={421} cy={193} rx={5.5} ry={7} />
              <circle data-part="glint-left" cx={381} cy={190} r={1.6} fill="#fff" />
              <circle data-part="glint-right" cx={423} cy={190} r={1.6} fill="#fff" />
            </g>

            <g stroke={C.frame} strokeWidth={2.2} fill="none">
              <circle cx={379} cy={194} r={16.5} fill="#fff" fillOpacity={0.12} />
              <circle cx={421} cy={194} r={16.5} fill="#fff" fillOpacity={0.12} />
              <path d="M395.5 191 Q400 187 404.5 191" />
              <path d="M362.5 190 L349 186" />
              <path d="M437.5 190 L451 186" />
            </g>

            <path d="M401 203 Q405 215 398 222 Q402 225 407 222" stroke={C.skinShade} strokeWidth={2.6} fill="none" strokeLinecap="round" />

            <defs>
              <clipPath id="interviewer-mouth-clip">
                <path data-part="mouth-clip" d="M385 242 Q400 244 415 242 Q400 246 385 242Z" />
              </clipPath>
            </defs>
            <g data-part="mouth">
              <path data-part="mouth-inner" d="M385 242 Q400 244 415 242 Q400 246 385 242Z" fill={C.mouth} />
              <g clipPath="url(#interviewer-mouth-clip)">
                <rect data-part="teeth" x={380} y={236} width={40} height={6} fill={C.teeth} />
              </g>
              <path
                data-part="lips"
                d="M385 242 Q400 245 415 242"
                stroke={C.lip}
                strokeWidth={3.2}
                strokeLinecap="round"
                strokeLinejoin="round"
                fill="none"
              />
            </g>
          </g>
        </g>

        {/* Hands: pivot at an elbow below the frame. */}
        <g data-part="arm-left" transform="translate(286 585) rotate(-62)">
          <Hand part="hand-left" side="left" />
        </g>
        <g data-part="arm-right" transform="translate(514 585) rotate(62)">
          <Hand part="hand-right" side="right" />
        </g>
        </g>
      </svg>
    );
  },
);
