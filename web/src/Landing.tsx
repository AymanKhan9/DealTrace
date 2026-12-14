"use client";
import { useState, useEffect, useRef, type ReactNode } from "react";
import {
  ArrowRight,
  ArrowUpRight,
  CaretDown,
  FileText,
  GitBranch,
  Graph,
  List,
  Play,
  Plus,
  CheckCircle,
  LockKey,
  X,
  ClockCounterClockwise,
  Scales,
  DownloadSimple,
  ChartBar,
  Key,
  SealCheck,
  HardDrives,
  Receipt,
} from "@phosphor-icons/react";
import { Brand, Theme, personalHome } from "./Brand";
import {
  LazyMotion,
  domAnimation,
  useReducedMotion,
  useScroll,
  useTransform,
  useMotionValueEvent,
} from "motion/react";
import * as m from "motion/react-m";
import agreement from "../../dealtrace/nda/example.txt?raw";
import reviewLight from "./images/shots/review-light.webp";
import reviewDark from "./images/shots/review-dark.webp";
import sourceLight from "./images/shots/source-light.webp";
import sourceDark from "./images/shots/source-dark.webp";
import timelineLight from "./images/shots/timeline-light.webp";
import timelineDark from "./images/shots/timeline-dark.webp";
import mapLight from "./images/shots/map-light.webp";
import mapDark from "./images/shots/map-dark.webp";
import keyLight from "./images/shots/key-light.webp";
import keyDark from "./images/shots/key-dark.webp";
import "@fontsource/source-serif-4/latin-400.css";
import "./landing.css";

const ease = [0.16, 1, 0.3, 1] as const;

type Picture = { light: string; dark: string; w: number; h: number };
const shots = {
  review: { light: reviewLight, dark: reviewDark, w: 2200, h: 1375 },
  source: { light: sourceLight, dark: sourceDark, w: 1100, h: 1100 },
  timeline: { light: timelineLight, dark: timelineDark, w: 1600, h: 473 },
  map: { light: mapLight, dark: mapDark, w: 1600, h: 923 },
  key: { light: keyLight, dark: keyDark, w: 1056, h: 900 },
};

function Shot({ pic, alt }: { pic: Picture; alt: string }) {
  return (
    <span className="l-shot">
      {(["light", "dark"] as const).map((mode) => (
        <img
          key={mode}
          className={"is-" + mode}
          src={pic[mode]}
          alt={mode === "light" ? alt : ""}
          width={pic.w}
          height={pic.h}
          loading="lazy"
          decoding="async"
        />
      ))}
    </span>
  );
}

export function Reveal({
  children,
  delay = 0,
  className = "",
}: {
  children: ReactNode;
  delay?: number;
  className?: string;
}) {
  const reduce = useReducedMotion();
  return (
    <m.div
      className={"l-reveal " + className}
      initial={{ opacity: 0, y: 28 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.15 }}
      transition={{ ease, duration: 0.8, delay: reduce ? 0 : delay }}
    >
      {children}
    </m.div>
  );
}

function Hero({ start, demo }: { start: ReactNode; demo: string }) {
  const stage = useRef<HTMLDivElement>(null);
  const reduce = useReducedMotion();
  const { scrollYProgress } = useScroll({
    target: stage,
    offset: ["start end", "start 0.18"],
  });
  const tilt = useTransform(scrollYProgress, [0, 1], [reduce ? 0 : 24, 0]);
  const scale = useTransform(scrollYProgress, [0, 1], [reduce ? 1 : 0.9, 1]);
  const lift = useTransform(scrollYProgress, [0, 1], [reduce ? 0 : 40, 0]);
  return (
    <section className="l-hero">
      <div className="l-shell l-hero-copy">
        <h1>
          <span>Every clause,</span> <span>connected.</span>
        </h1>
        <div className="l-hero-side">
          <p>
            DealTrace maps how contract clauses qualify each other, then shows
            the exact passage behind every finding.
          </p>
          <div className="l-ctas">
            {start}
            <a className="l-btn l-secondary" href={demo}>
              <Play weight="fill" />
              View demo
            </a>
          </div>
        </div>
      </div>
      <div ref={stage} className="l-shell l-stage">
        <m.div
          className="l-frame"
          style={{ rotateX: tilt, scale, y: lift }}
        >
          <Shot
            pic={shots.review}
            alt="DealTrace review of a fictional NDA, showing the retention finding with three cited excerpts"
          />
        </m.div>
      </div>
    </section>
  );
}

const results = [
  { name: "Vector RAG", score: 66.33 },
  { name: "Hybrid RAG", score: 70.64 },
  { name: "Hybrid + reranker", score: 72.84 },
  { name: "Trained hybrid", score: 85.65 },
  { name: "DealTrace graph", score: 85.7, ours: true },
];

function Proof({ report }: { report: string }) {
  const reduce = useReducedMotion();
  return (
    <section className="l-proof" id="benchmarks">
      <div className="l-shell">
        <Reveal className="l-head">
          <div className="l-kicker">
            <ChartBar weight="bold" />
            ContractNLI benchmark
          </div>
          <h2>Same reader. Same text. Only retrieval changes.</h2>
          <p>
            Accuracy on all 2,091 claims in the official ContractNLI test split.
          </p>
        </Reveal>
        <div className="l-bars">
          {results.map(({ name, score, ours }, i) => (
            <div className={"l-bar-row" + (ours ? " is-ours" : "")} key={name}>
              <span>{name}</span>
              <div className="l-bar-track">
                <m.i
                  style={{ width: score + "%" }}
                  initial={reduce ? false : { scaleX: 0 }}
                  whileInView={{ scaleX: 1 }}
                  viewport={{ once: true, amount: 0.6 }}
                  transition={{ duration: 1.1, delay: i * 0.09, ease }}
                />
              </div>
              <m.b
                initial={reduce ? false : { opacity: 0 }}
                whileInView={{ opacity: 1 }}
                viewport={{ once: true, amount: 0.6 }}
                transition={{ duration: 0.5, delay: 0.5 + i * 0.09 }}
              >
                {score.toFixed(2)}%
              </m.b>
            </div>
          ))}
        </div>
        <Reveal className="l-note">
          Trained hybrid comes within one answer on accuracy. The graph pulls
          ahead where a claim needs more than one passage.
          <a className="l-link" href={report}>
            Inspect the results <ArrowUpRight />
          </a>
        </Reveal>
        <div className="l-stats">
          <Reveal className="l-stat l-stat-lead">
            <strong>56.65%</strong>
            <p>
              of multi-passage claims got complete evidence. Trained hybrid
              reached 51.12%, vector search 2.69%.
            </p>
          </Reveal>
          <Reveal className="l-stat" delay={0.08}>
            <strong>109 ms</strong>
            <p>per claim on a laptop CPU, after indexing.</p>
          </Reveal>
          <Reveal className="l-stat" delay={0.16}>
            <strong>$0</strong>
            <p>in API spend. The reader runs locally.</p>
          </Reveal>
        </div>
      </div>
    </section>
  );
}

const clauses = agreement.trim().split("\n");
const example = [
  {
    title: "Read the clause",
    icon: FileText,
    text: "Start with the obligation. When the agreement ends, the receiving party must return or destroy all copies.",
    highlight:
      "return or destroy all Confidential Information, including all copies.",
    line: 12,
    result: "Return or destruction required",
  },
  {
    title: "Follow the exception",
    icon: GitBranch,
    text: "The next sentence points back to Section 6 and changes what the receiving party can keep.",
    highlight: "retain a single archival copy",
    line: 13,
    result: "One archival copy permitted",
  },
  {
    title: "Verify the finding",
    icon: SealCheck,
    text: "Check the condition before you sign off. The copy is for legal compliance, so it doesn't authorize a general backup.",
    highlight: "solely to comply with applicable law.",
    line: 13,
    result: "Only for legal compliance",
  },
];

function Story({ demo }: { demo: string }) {
  const [step, pick] = useState(0);
  const track = useRef<HTMLElement>(null);
  const reduce = useReducedMotion();
  const { scrollYProgress } = useScroll({
    target: track,
    offset: ["start start", "end end"],
  });
  const fill = useTransform(scrollYProgress, [0, 1], [0, 1]);
  const pinned = () => matchMedia("(min-width: 900px)").matches;
  useMotionValueEvent(scrollYProgress, "change", (v) => {
    if (pinned()) pick(Math.min(2, Math.max(0, Math.floor(v * 3))));
  });
  function go(i: number) {
    pick(i);
    const el = track.current;
    if (!el || !pinned()) return;
    const room = el.offsetHeight - innerHeight;
    const top = el.getBoundingClientRect().top + scrollY;
    scrollTo({
      top: top + room * ((i + 0.5) / 3),
      behavior: reduce ? "instant" : "smooth",
    });
  }
  const current = example[step];
  return (
    <section ref={track} id="how-it-works" className="l-story">
      <div className="l-pin">
        <div className="l-shell l-walk">
          <div className="l-process">
            <h2>What does the fine print change?</h2>
            <p className="l-lede">
              Follow the evidence in a fictional NDA between Birch Point and
              Harbor Street.
            </p>
            <div className="l-steps">
              <m.span className="l-progress" style={{ scaleY: fill }} />
              {example.map(({ title, icon: Icon, text }, i) => (
                <div
                  className={"l-step" + (step === i ? " is-on" : "")}
                  key={title}
                >
                  <button
                    type="button"
                    aria-pressed={step === i}
                    aria-controls="l-extract"
                    onClick={() => go(i)}
                  >
                    <Icon weight={step === i ? "fill" : "regular"} />
                    {title}
                  </button>
                  <p>{text}</p>
                </div>
              ))}
            </div>
            <a className="l-link" href={demo}>
              Open the full review <ArrowUpRight />
            </a>
          </div>
          <div className="l-pane">
            <article id="l-extract" aria-live="polite">
              <header>
                <span>Bilateral nondisclosure agreement</span>
                <span>Section 6</span>
              </header>
              <p className="l-dim">{clauses[11]}</p>
              {[12, 13].map((i) => {
                const words = clauses[i];
                const linked = i === 13 && step > 0;
                const [before, after] = words.split(current.highlight);
                return (
                  <div className={"l-clause" + (linked ? " is-linked" : "")} key={i}>
                    {i === 13 && (
                      <small aria-hidden={!linked}>
                        <GitBranch weight="bold" />
                        Qualifies Section 6
                      </small>
                    )}
                    <p>
                      {i === current.line ? (
                        <>
                          {before}
                          <mark key={step}>{current.highlight}</mark>
                          {after}
                        </>
                      ) : (
                        words
                      )}
                    </p>
                  </div>
                );
              })}
              <p className="l-dim">{clauses[14]}</p>
              <div className="l-result" key={step}>
                <CheckCircle weight="fill" />
                {current.result}
              </div>
            </article>
          </div>
        </div>
      </div>
    </section>
  );
}

type Tool = {
  name: string;
  icon: typeof FileText;
  detail: string;
  url: string;
  pic?: Picture;
  stat?: string;
};

function Tools({ tools }: { tools: Tool[] }) {
  return (
    <section className="l-tools">
      <div className="l-shell">
        <Reveal>
          <h2>Every finding links back to the source.</h2>
        </Reveal>
        <nav aria-label="Review tools" className="l-bento">
          {tools.map(({ name, detail, icon: Icon, url, pic, stat }, i) => (
            <Reveal
              key={name}
              delay={i * 0.07}
              className={"l-cell" + (pic ? " has-pic" : " is-solid")}
            >
              <a href={url}>
                <span className="l-cell-text">
                  <Icon />
                  <span>
                    {name}
                    <small>{detail}</small>
                  </span>
                  <ArrowUpRight className="l-go" />
                </span>
                {pic && <Shot pic={pic} alt="" />}
                {stat && <strong>{stat}</strong>}
              </a>
            </Reveal>
          ))}
        </nav>
      </div>
    </section>
  );
}

function Private({ hydra }: { hydra: string }) {
  const card = useRef<HTMLDivElement>(null);
  const reduce = useReducedMotion();
  const { scrollYProgress } = useScroll({
    target: card,
    offset: ["start end", "end start"],
  });
  const drift = useTransform(scrollYProgress, [0, 1], reduce ? [0, 0] : [60, -60]);
  const turn = useTransform(scrollYProgress, [0, 1], reduce ? [0, 0] : [-3, 2]);
  return (
    <section className="l-own">
      <div className="l-shell l-pair">
        <Reveal className="l-take">
          <div className="l-kicker">
            <LockKey weight="bold" />
            DealTrace Personal
          </div>
          <h2>Keep the contract on your device.</h2>
          <ul>
            <li>
              <HardDrives />
              <span>
                The text and your notes stay in the browser. No account.
              </span>
            </li>
            <li>
              <Key />
              <span>
                Your own HydraDB key, encrypted with AES-256-GCM on this device.
              </span>
            </li>
            <li>
              <Receipt />
              <span>Graph usage bills to your Ship account, not ours.</span>
            </li>
          </ul>
          <div className="l-ctas">
            <a className="l-btn" href="./browser/dealtrace-personal.zip" download>
              <DownloadSimple weight="bold" />
              Download Personal
            </a>
            <a className="l-link" href={hydra}>
              Set up HydraDB <ArrowUpRight />
            </a>
          </div>
        </Reveal>
        <div className="l-key" ref={card}>
          <m.div style={{ y: drift, rotate: turn }}>
            <Shot
              pic={shots.key}
              alt="The Connect your own HydraDB key dialog in DealTrace Personal"
            />
          </m.div>
        </div>
      </div>
    </section>
  );
}

const faq = [
  [
    "Do I need a HydraDB subscription?",
    "No. Personal can review a text NDA in your browser without an account. To use Ship for full screening, run the local helper and connect your own database and API key. Ship usage may incur charges.",
  ],
  [
    "What happens to my documents?",
    "In Personal, the text and your notes stay on your device. If you authorize Ship for a document, it receives numbered links between passages. The separate live workspace can retain source text in local HydraDB. Use public or practice files there.",
  ],
  [
    "Which files can I review?",
    "Personal reads a UTF-8 text file up to 5 MiB and 180,000 characters. Full screening also accepts HTML. Export the text from a PDF or Word document before opening it here.",
  ],
  [
    "How do I come back to a review?",
    "Download Evidence JSON before leaving. Reopen the same document with the same reader, then choose Restore reviews. The export includes document text, so store it with the original.",
  ],
  [
    "Can I rely on the suggestions?",
    "Treat each finding as a starting point. Review the cited passages, check any exceptions, and record your own assessment before sharing the schedule.",
  ],
];

export default function Landing({
  standalone = false,
}: {
  standalone?: boolean;
}) {
  const [mobile, menu] = useState(false);
  const [product, toggle] = useState(false);
  const head = useRef<HTMLElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const hamburger = useRef<HTMLButtonElement>(null);
  const [personal, setPersonal] = useState("./browser/");
  useEffect(() => {
    if (!standalone) setPersonal(personalHome());
  }, [standalone]);
  const demo = "./demo/";
  const [preview, markPreview] = useState(false);
  useEffect(() => {
    markPreview(location.port === "8732");
  }, []);
  const workspace = standalone ? personal : "?view=timeline";
  const benchmark = standalone ? demo + "#benchmarks" : "?view=benchmark";
  const key = personal + "#hydradb";
  const products = [
    {
      name: "DealTrace Personal",
      icon: LockKey,
      detail: "Review in your browser",
      url: personal,
    },
    ...(!standalone && !preview
      ? [
          {
            name: "NDA review",
            icon: FileText,
            detail: "Screen with local HydraDB",
            url: "?view=nda",
          },
          {
            name: "Rights review",
            icon: Scales,
            detail: "Manage grants and transfers",
            url: "?view=desk",
          },
        ]
      : []),
    ...(!standalone
      ? [
          {
            name: "Live workspace",
            icon: Graph,
            detail: "Explore the CytoDyn case",
            url: workspace,
          },
        ]
      : []),
    {
      name: "HydraDB settings",
      icon: Key,
      detail: "Connect your own account",
      url: key,
    },
  ];
  const tools: Tool[] = standalone
    ? [
        {
          name: "NDA review",
          icon: FileText,
          detail: "Check 17 contract terms against the source",
          url: personal,
          pic: shots.source,
        },
        {
          name: "Example review",
          icon: GitBranch,
          detail: "Explore cited evidence",
          url: demo,
          pic: shots.review,
        },
        {
          name: "Benchmarks",
          icon: ChartBar,
          detail: "Inspect every score",
          url: benchmark,
          stat: "2,091 claims",
        },
        {
          name: "Local setup",
          icon: Key,
          detail: "Use your own HydraDB key",
          url: key,
        },
      ]
    : [
        {
          name: "NDA review",
          icon: FileText,
          detail: "Check 17 contract terms against the source",
          url: preview ? personal : "?view=nda",
          pic: shots.source,
        },
        {
          name: "Rights timeline",
          icon: ClockCounterClockwise,
          detail: "Trace license transfers by date",
          url: workspace,
          pic: shots.timeline,
        },
        {
          name: "Evidence map",
          icon: Graph,
          detail: "Explore clause links",
          url: "?view=map",
          pic: shots.map,
        },
        {
          name: "Compare drafts",
          icon: GitBranch,
          detail: "See what changed and which clauses depend on it",
          url: "?view=drafts",
        },
      ];
  function close() {
    menu(false);
    toggle(false);
  }
  useEffect(() => {
    function outside(e: Event) {
      if (!head.current?.contains(e.target as Node)) close();
    }
    function keydown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        if (product) {
          toggle(false);
          trigger.current?.focus();
        } else if (mobile) {
          menu(false);
          hamburger.current?.focus();
        }
      }
    }
    document.addEventListener("pointerdown", outside);
    document.addEventListener("focusin", outside);
    document.addEventListener("keydown", keydown);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("focusin", outside);
      document.removeEventListener("keydown", keydown);
    };
  }, [mobile, product]);
  useEffect(() => {
    if (location.hash)
      document
        .getElementById(location.hash.slice(1))
        ?.scrollIntoView({ behavior: "instant" });
  }, []);
  const start = (
    <a className="l-btn" href={personal}>
      {standalone ? "Open Personal" : "Start a review"}
      <ArrowRight weight="bold" />
    </a>
  );
  return (
    <LazyMotion features={domAnimation} strict>
      <div className="landing">
        <a className="l-skip" href="#content">
          Skip to content
        </a>
        <header ref={head} className="l-header">
          <div className="l-shell l-bar">
            <Brand />
            <nav
              className={mobile ? "is-open" : ""}
              aria-label="Main navigation"
              id="l-nav"
              onClick={(e) => {
                if ((e.target as Element).closest("a")) close();
              }}
            >
              <div className="l-product">
                <button
                  ref={trigger}
                  aria-expanded={product}
                  aria-controls="l-menu"
                  onClick={() => toggle(!product)}
                >
                  Product
                  <CaretDown weight="bold" />
                </button>
                <div id="l-menu" hidden={!product}>
                  {products.map(({ icon: Icon, url, name, detail }) => (
                    <a key={name} href={url}>
                      <Icon />
                      <span>
                        {name}
                        <small>{detail}</small>
                      </span>
                    </a>
                  ))}
                </div>
              </div>
              <a href="#how-it-works">How it works</a>
              <a href="#benchmarks">Benchmarks</a>
              <a href="#faq">FAQ</a>
            </nav>
            <div className="l-controls">
              <Theme />
              <a href={workspace} className="l-btn">
                {standalone ? "Open Personal" : "Open workspace"}
                <ArrowUpRight weight="bold" />
              </a>
              <button
                aria-label={mobile ? "Close navigation" : "Open navigation"}
                ref={hamburger}
                aria-expanded={mobile}
                aria-controls="l-nav"
                className="l-toggle"
                onClick={() => {
                  menu(!mobile);
                  toggle(false);
                }}
              >
                {mobile ? <X /> : <List />}
              </button>
            </div>
          </div>
        </header>
        <main id="content">
          <Hero start={start} demo={demo} />
          <Proof report={benchmark} />
          <Story demo={demo} />
          <Tools tools={tools} />
          <Private hydra={key} />
          <section className="l-faq" id="faq">
            <div className="l-shell l-faq-grid">
              <Reveal>
                <h2>Common questions</h2>
              </Reveal>
              <Reveal className="l-answers" delay={0.08}>
                {faq.map(([title, answer]) => (
                  <details key={title} name="dealtrace-faq">
                    <summary>
                      {title}
                      <Plus />
                    </summary>
                    <p>{answer}</p>
                  </details>
                ))}
              </Reveal>
            </div>
          </section>
          <section className="l-close">
            <Reveal className="l-shell">
              <h2>Read the exception before you sign.</h2>
              <div className="l-ctas">{start}</div>
            </Reveal>
          </section>
        </main>
        <footer className="l-shell l-end">
          <Brand />
          <div>
            <a href={personal}>Personal</a>
            <a href={demo}>View demo</a>
            <a href={benchmark}>Benchmarks</a>
          </div>
          <small>Built with SelfGraph and HydraDB</small>
        </footer>
      </div>
    </LazyMotion>
  );
}
