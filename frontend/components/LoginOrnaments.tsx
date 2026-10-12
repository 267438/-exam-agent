/**
 * 登录页背景上的书桌小物。
 *
 * 配色对齐全局背景图里的书封蓝与纸面，摆在卡片外侧的空白处。
 * 悬停时内层晃一下；窄屏藏起来，避免盖住表单。
 */

const PIECES: {
  key: string;
  tilt: string;
  duration: string;
  lively?: boolean;
  className: string;
  graphic: React.ReactNode;
}[] = [
  {
    key: "pencil",
    tilt: "-16deg",
    duration: "0.72s",
    className: "login-ornament--pencil",
    graphic: <Pencil />,
  },
  {
    key: "clip",
    tilt: "18deg",
    duration: "0.62s",
    lively: true,
    className: "login-ornament--clip",
    graphic: <Paperclip />,
  },
  {
    key: "note",
    tilt: "7deg",
    duration: "0.78s",
    className: "login-ornament--note",
    graphic: <NoteCard />,
  },
  {
    key: "tile",
    tilt: "-8deg",
    duration: "0.58s",
    lively: true,
    className: "login-ornament--tile",
    graphic: <LooseTile />,
  },
];

export default function LoginOrnaments() {
  return (
    <div className="pointer-events-none absolute inset-0 hidden lg:block" aria-hidden="true">
      {PIECES.map((piece) => (
        <div
          key={piece.key}
          className={`login-ornament pointer-events-auto absolute ${piece.className}`}
          style={
            {
              "--tilt": piece.tilt,
              "--wobble-duration": piece.duration,
            } as React.CSSProperties
          }
        >
          <div className={piece.lively ? "login-ornament__rest is-lively" : "login-ornament__rest"}>
            <div className="login-ornament__body">{piece.graphic}</div>
          </div>
        </div>
      ))}
    </div>
  );
}

function Pencil() {
  return (
    <svg viewBox="0 0 168 44" className="block h-auto w-full">
      <rect x="14" y="12" width="18" height="20" rx="5" fill="#d5e4f2" />
      <rect x="30" y="12" width="9" height="20" fill="#c6ab84" />
      <path d="M33.2 13.5v17M36.4 13.5v17" stroke="#b89a72" strokeWidth="0.8" />
      <rect x="39" y="12" width="90" height="20" fill="#849cb8" />
      <path d="M39 16.5h90" stroke="#a9c0d6" strokeWidth="1.6" opacity="0.85" />
      <path d="M129 12l30 10-30 10z" fill="#ead7b4" />
      <path d="M147 16.2 159 22l-12 5.8z" fill="#5c6772" />
    </svg>
  );
}

function Paperclip() {
  return (
    <svg viewBox="0 0 48 80" className="block h-auto w-full" fill="none">
      <path
        d="M30 14c0-4.4-3.6-8-8-8s-8 3.6-8 8v40c0 6.6 5.4 12 12 12s12-5.4 12-12V26c0-4.4-3.6-8-8-8s-8 3.6-8 8v24"
        stroke="#849cb8"
        strokeWidth="4"
        strokeLinecap="round"
      />
    </svg>
  );
}

function NoteCard() {
  return (
    <svg viewBox="0 0 128 96" className="block h-auto w-full">
      <path
        d="M12 8h70v32h34v44a8 8 0 0 1-8 8H12a8 8 0 0 1-8-8V16a8 8 0 0 1 8-8z"
        fill="#fbf8f3"
        stroke="#b7c6d6"
        strokeWidth="1.5"
        strokeLinejoin="round"
      />
      <path
        d="M82 8.75V40h33.2L82 8.75z"
        fill="#e3eef8"
        stroke="#b7c6d6"
        strokeWidth="1.5"
        strokeLinejoin="round"
      />
      <path
        d="M18 52h74M18 64h74M18 76h42"
        stroke="#b7c6d6"
        strokeWidth="2"
        strokeLinecap="round"
      />
    </svg>
  );
}

function LooseTile() {
  return (
    <svg viewBox="0 0 72 72" className="block h-auto w-full">
      <rect x="3" y="3" width="66" height="66" rx="16" fill="#7e9db8" />
      <ellipse cx="28" cy="24" rx="14" ry="8" fill="#ffffff" opacity="0.28" />
    </svg>
  );
}
