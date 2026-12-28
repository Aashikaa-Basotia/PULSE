import gsap from 'gsap';
import { useEffect, useRef } from 'react';

interface IntroSequenceProps {
  onComplete: () => void;
}

const WAVE_LEFT_PATH = 'M 60 210 L 420 210 L 456 210 L 474 196 L 492 224';
const WAVE_PEAK_PATH = 'M 492 224 L 518 118 L 548 286 L 574 210';
const WAVE_RIGHT_PATH = 'M 574 210 L 604 192 L 626 210 L 1140 210';

const ARCH_PATHS = [
  'M 210 210 L 460 210',
  'M 460 210 C 560 210, 590 132, 720 132 L 930 132',
  'M 460 210 C 560 210, 590 288, 720 288 L 930 288',
  'M 460 210 L 720 210',
];

export function IntroSequence({ onComplete }: IntroSequenceProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const completedRef = useRef(false);
  const tlRef = useRef<gsap.core.Timeline | null>(null);

  const finish = () => {
    if (completedRef.current) return;
    completedRef.current = true;
    onComplete();
  };

  const handleSkip = () => {
    if (completedRef.current) return;
    tlRef.current?.kill();
    if (containerRef.current) {
      gsap.to(containerRef.current, {
        opacity: 0,
        duration: 0.28,
        ease: 'power2.out',
        onComplete: finish,
      });
    } else {
      finish();
    }
  };

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const ctx = gsap.context(() => {
      const wavePaths = gsap.utils.toArray<SVGPathElement>('.intro-wave-path');
      const archPaths = gsap.utils.toArray<SVGPathElement>('.intro-arch-path');

      for (const path of [...wavePaths, ...archPaths]) {
        const len = path.getTotalLength();
        gsap.set(path, { strokeDasharray: len, strokeDashoffset: len });
      }

      gsap.set('.intro-wake-dot', { scale: 0, opacity: 0, transformOrigin: 'center' });
      gsap.set('.intro-wake-ring', { scale: 0.4, opacity: 0, transformOrigin: 'center' });
      gsap.set('.intro-wordmark', { opacity: 0, letterSpacing: '0.52em', y: 6 });
      gsap.set('.intro-tagline', { opacity: 0, y: 8 });
      gsap.set('.intro-arch-group', { opacity: 0 });
      gsap.set('.intro-arch-node', { opacity: 0, scale: 0.85, transformOrigin: 'center' });
      gsap.set('.intro-arch-pulse', { opacity: 0 });

      const tl = gsap.timeline({
        onComplete: finish,
      });
      tlRef.current = tl;

      // Scene 1 — Wake up (0.0s -> 1.45s)
      tl.to('.intro-wake-dot', {
        scale: 1,
        opacity: 1,
        duration: 0.32,
        ease: 'power2.out',
      })
        .to(
          '.intro-wake-ring',
          {
            scale: 2.2,
            opacity: 0.55,
            duration: 0.45,
            ease: 'power2.out',
          },
          '<0.08',
        )
        .to('.intro-wake-ring', {
          scale: 3.1,
          opacity: 0,
          duration: 0.4,
          ease: 'power2.out',
        })
        .to(
          '.intro-wave-left',
          {
            strokeDashoffset: 0,
            duration: 0.48,
            ease: 'power1.inOut',
          },
          '-=0.55',
        )
        .to('.intro-wave-peak', {
          strokeDashoffset: 0,
          duration: 0.34,
          ease: 'power2.inOut',
        })
        .to('.intro-wave-right', {
          strokeDashoffset: 0,
          duration: 0.46,
          ease: 'power2.out',
        })
        .to(
          '.intro-wake-dot',
          {
            opacity: 0,
            duration: 0.2,
          },
          '<',
        )

        // Scene 2 — Wordmark reveal (1.25s -> 2.55s)
        .to(
          '.intro-wave-layer',
          {
            opacity: 0.28,
            duration: 0.55,
            ease: 'power2.out',
          },
          '-=0.25',
        )
        .to(
          '.intro-wordmark',
          {
            opacity: 1,
            letterSpacing: '0.28em',
            y: 0,
            duration: 0.72,
            ease: 'power3.out',
          },
          '<0.04',
        )
        .to(
          '.intro-tagline',
          {
            opacity: 1,
            y: 0,
            duration: 0.5,
            ease: 'power2.out',
          },
          '-=0.35',
        )
        .to({}, { duration: 0.35 })

        // Scene 3 — Architecture morph (2.55s -> 3.95s)
        .to('.intro-wordmark-group', {
          opacity: 0,
          y: -10,
          duration: 0.38,
          ease: 'power2.inOut',
        })
        .to(
          '.intro-wave-layer',
          {
            opacity: 0,
            duration: 0.35,
            ease: 'power2.inOut',
          },
          '<',
        )
        .to(
          '.intro-arch-group',
          {
            opacity: 1,
            duration: 0.25,
          },
          '<0.1',
        )
        .to(
          archPaths,
          {
            strokeDashoffset: 0,
            duration: 0.62,
            stagger: 0.06,
            ease: 'power2.inOut',
          },
          '<',
        )
        .to(
          '.intro-arch-node',
          {
            opacity: 1,
            scale: 1,
            duration: 0.36,
            stagger: 0.07,
            ease: 'back.out(1.4)',
          },
          '-=0.45',
        )
        .to(
          '.intro-arch-pulse',
          {
            opacity: 1,
            duration: 0.15,
          },
          '-=0.15',
        )
        .fromTo(
          '.intro-arch-pulse-a',
          { attr: { cx: 210, cy: 210 } },
          { attr: { cx: 460, cy: 210 }, duration: 0.45, ease: 'power1.inOut' },
          '<',
        )
        .to('.intro-arch-pulse-a', {
          attr: { cx: 930, cy: 132 },
          duration: 0.45,
          ease: 'power1.out',
        })
        .fromTo(
          '.intro-arch-pulse-b',
          { attr: { cx: 460, cy: 210 } },
          { attr: { cx: 930, cy: 288 }, duration: 0.5, ease: 'power1.out' },
          '<0.05',
        )

        // Scene 4 — Smooth reveal (3.95s -> 4.65s)
        .to(el, {
          opacity: 0,
          duration: 0.6,
          ease: 'power2.inOut',
        });
    }, containerRef);

    return () => {
      ctx.revert();
    };
  }, []);

  return (
    <div
      ref={containerRef}
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#080808] text-[#F5F5F5]"
      role="dialog"
      aria-label="PULSE Opening Sequence"
    >
      <button
        type="button"
        onClick={handleSkip}
        className="absolute right-6 top-6 z-10 rounded-md border border-white/[0.1] bg-[#080808]/80 px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-[#929292] transition hover:border-white/25 hover:text-[#F5F5F5]"
      >
        Skip Intro
      </button>

      <div className="relative flex w-full flex-col items-center justify-center px-6 lg:px-12">
        <svg
          viewBox="0 0 1200 420"
          className="h-auto w-full overflow-visible"
          aria-hidden="true"
        >
          {/* Scene 1 & 2: Heartbeat Waveform */}
          <g className="intro-wave-layer">
            <path
              d={WAVE_LEFT_PATH}
              className="intro-wave-path intro-wave-left"
              fill="none"
              stroke="rgba(245,245,245,0.72)"
              strokeWidth="1.25"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
            <path
              d={WAVE_PEAK_PATH}
              className="intro-wave-path intro-wave-peak"
              fill="none"
              stroke="#B59A62"
              strokeWidth="1.75"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
            <path
              d={WAVE_RIGHT_PATH}
              className="intro-wave-path intro-wave-right"
              fill="none"
              stroke="rgba(245,245,245,0.72)"
              strokeWidth="1.25"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
            <circle
              className="intro-wake-ring"
              cx="600"
              cy="210"
              r="14"
              fill="none"
              stroke="rgba(245,245,245,0.35)"
              strokeWidth="1"
            />
            <circle
              className="intro-wake-dot"
              cx="600"
              cy="210"
              r="3"
              fill="#F5F5F5"
            />
          </g>

          {/* Scene 3: Architecture Morph */}
          <g className="intro-arch-group">
            {ARCH_PATHS.map((d, i) => (
              <path
                key={i}
                d={d}
                className="intro-arch-path"
                fill="none"
                stroke="rgba(255,255,255,0.2)"
                strokeWidth="1.15"
              />
            ))}

            {/* Animated pulse dots */}
            <circle
              className="intro-arch-pulse intro-arch-pulse-a"
              cx="210"
              cy="210"
              r="3.2"
              fill="#B59A62"
            />
            <circle
              className="intro-arch-pulse intro-arch-pulse-b"
              cx="460"
              cy="210"
              r="2.6"
              fill="#F5F5F5"
            />

            {/* Minimal Nodes */}
            <g className="intro-arch-node">
              <rect
                x="146"
                y="188"
                width="128"
                height="44"
                rx="6"
                fill="#171717"
                stroke="rgba(255,255,255,0.16)"
                strokeWidth="1"
              />
              <text
                x="210"
                y="214"
                textAnchor="middle"
                fill="#F5F5F5"
                fontSize="11"
                fontFamily="JetBrains Mono, monospace"
                letterSpacing="2"
              >
                API
              </text>
            </g>

            <g className="intro-arch-node">
              <rect
                x="392"
                y="184"
                width="136"
                height="52"
                rx="6"
                fill="#171717"
                stroke="rgba(181,154,98,0.55)"
                strokeWidth="1"
              />
              <text
                x="460"
                y="214"
                textAnchor="middle"
                fill="#F5F5F5"
                fontSize="11"
                fontFamily="JetBrains Mono, monospace"
                letterSpacing="2"
              >
                POSTGRES
              </text>
            </g>

            <g className="intro-arch-node">
              <rect
                x="720"
                y="188"
                width="140"
                height="44"
                rx="6"
                fill="#171717"
                stroke="rgba(255,255,255,0.14)"
                strokeWidth="1"
              />
              <text
                x="790"
                y="214"
                textAnchor="middle"
                fill="#D8D8D8"
                fontSize="11"
                fontFamily="JetBrains Mono, monospace"
                letterSpacing="1.8"
              >
                EVENT LOG
              </text>
            </g>

            <g className="intro-arch-node">
              <rect
                x="864"
                y="110"
                width="140"
                height="44"
                rx="6"
                fill="#171717"
                stroke="rgba(255,255,255,0.16)"
                strokeWidth="1"
              />
              <text
                x="934"
                y="136"
                textAnchor="middle"
                fill="#F5F5F5"
                fontSize="11"
                fontFamily="JetBrains Mono, monospace"
                letterSpacing="1.8"
              >
                SCHEDULER
              </text>
            </g>

            <g className="intro-arch-node">
              <rect
                x="864"
                y="266"
                width="140"
                height="44"
                rx="6"
                fill="#171717"
                stroke="rgba(255,255,255,0.16)"
                strokeWidth="1"
              />
              <text
                x="934"
                y="292"
                textAnchor="middle"
                fill="#F5F5F5"
                fontSize="11"
                fontFamily="JetBrains Mono, monospace"
                letterSpacing="1.8"
              >
                WORKERS
              </text>
            </g>
          </g>
        </svg>

        {/* Scene 2 Wordmark overlay */}
        <div className="intro-wordmark-group pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
          <div className="intro-wordmark text-[42px] font-semibold tracking-[0.28em] text-[#F5F5F5] sm:text-[60px]">
            PULSE
          </div>
          <div className="intro-tagline mt-3 font-mono text-[10.5px] uppercase tracking-[0.3em] text-[#929292] sm:text-[11.5px]">
            Durable Workflow Orchestration
          </div>
        </div>
      </div>
    </div>
  );
}
