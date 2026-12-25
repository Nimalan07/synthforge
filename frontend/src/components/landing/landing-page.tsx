"use client";

import Link from "next/link";
import { useState } from "react";
import {
  Activity,
  ArrowRight,
  BarChart3,
  Bot,
  CheckCircle2,
  Cpu,
  Database,
  FileSpreadsheet,
  GitBranch,
  Layers,
  Lock,
  Server,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  UploadCloud,
} from "lucide-react";
import { useAuth } from "@/components/auth/auth-provider";
import { LandingNavbar } from "./landing-navbar";

const PREVIEW_STEPS = [
  {
    id: "01",
    label: "Generate",
    title: "Synthetic Generation",
    description:
      "Fit tabular generators on preprocessed datasets with deterministic versioning.",
    demoBadge: "Gaussian Copula in Public Demo · CTGAN, TVAE & DP-VAE in Full Docker",
  },
  {
    id: "02",
    label: "Evaluate",
    title: "Fidelity & Utility",
    description:
      "Quantify KS, Wasserstein, TVD, correlation preservation, and TSTR vs TRTR utility.",
    demoBadge: "Available synchronously in Public Demo and Full Docker",
  },
  {
    id: "03",
    label: "Analyze",
    title: "Privacy & AI Intelligence",
    description:
      "Run empirical MIA, DCR, and attribute inference checks, plus multi-agent Copilot analysis.",
    demoBadge: "Privacy evaluation in Public Demo · Ollama + LangGraph Copilot in Full Docker",
  },
] as const;

const CAPABILITIES = [
  {
    title: "Synthetic Data Generation",
    icon: Sparkles,
    badge: "Demo + Full",
    description:
      "Generate realistic tabular records while keeping source dataset versions immutable.",
    items: [
      { label: "Gaussian Copula", mode: "Public Demo & Full" },
      { label: "CTGAN & TVAE", mode: "Full Deployment" },
    ],
  },
  {
    title: "Data Quality & Fidelity",
    icon: BarChart3,
    badge: "Public Demo",
    description:
      "Measure how faithfully synthetic columns and joint relationships match real data.",
    items: [
      { label: "Statistical similarity (KS, Wasserstein, TVD)", mode: "Public Demo & Full" },
      { label: "Correlation & distribution comparison", mode: "Public Demo & Full" },
    ],
  },
  {
    title: "Downstream Utility",
    icon: Activity,
    badge: "Public Demo",
    description:
      "Validate real-world ML readiness by benchmarking synthetic-trained models on real holdouts.",
    items: [
      { label: "TSTR vs TRTR benchmarking", mode: "Public Demo & Full" },
      { label: "Task-specific ML utility evaluation", mode: "Public Demo & Full" },
    ],
  },
  {
    title: "Privacy Analysis",
    icon: ShieldCheck,
    badge: "Demo + Full",
    description:
      "Assess empirical disclosure risk and explore differential privacy training workflows.",
    items: [
      { label: "MIA, DCR & attribute inference risk", mode: "Public Demo & Full" },
      { label: "Experimental DP-VAE & accounting", mode: "Full Deployment" },
    ],
  },
];

const WORKFLOW_STEPS = [
  {
    step: "01",
    title: "Upload Dataset",
    description: "Ingest CSV datasets with versioned metadata and schema profiling.",
    icon: UploadCloud,
  },
  {
    step: "02",
    title: "Preprocessing",
    description: "Clean, encode, and split datasets reproducibly before training.",
    icon: SlidersHorizontal,
  },
  {
    step: "03",
    title: "Synthetic Generation",
    description: "Train Gaussian Copula in demo or CTGAN, TVAE & DP-VAE in full mode.",
    icon: FileSpreadsheet,
  },
  {
    step: "04",
    title: "Evaluation",
    description: "Score statistical fidelity and TSTR vs TRTR downstream ML utility.",
    icon: BarChart3,
  },
  {
    step: "05",
    title: "Privacy Analysis",
    description: "Inspect empirical attack metrics and privacy-utility trade-offs.",
    icon: ShieldCheck,
  },
];

const ARCHITECTURE_LAYERS = [
  {
    layer: "Frontend",
    icon: Layers,
    summary: "Interactive multi-tenant workspace with strict CSP nonces and cookie-based auth.",
    stack: ["Next.js 16", "React", "Tailwind CSS"],
  },
  {
    layer: "Backend",
    icon: Server,
    summary: "Typed REST API enforcing RBAC, organization isolation, CSRF checks, and migrations.",
    stack: ["FastAPI", "SQLAlchemy", "PostgreSQL"],
  },
  {
    layer: "ML Engine",
    icon: Cpu,
    summary: "Modular synthesis, fidelity, utility, and privacy evaluation pipelines.",
    stack: ["Python", "Gaussian Copula", "CTGAN & TVAE", "Opacus Experimental DP-VAE"],
  },
  {
    layer: "Infrastructure",
    icon: Database,
    summary: "Asynchronous workers, experiment tracking, and local multi-agent LLM orchestration.",
    stack: ["Redis & Celery", "MLflow", "Docker", "Ollama & LangGraph"],
  },
];

const PUBLIC_DEMO_ITEMS = [
  "CSV dataset upload & statistical profiling",
  "Reproducible preprocessing & train/test splits",
  "Gaussian Copula synthetic data generation",
  "Fidelity evaluation & TSTR vs TRTR utility",
  "Empirical privacy risk evaluation (MIA, DCR)",
  "Authentication, tenant isolation & Supabase storage",
];

const FULL_PLATFORM_ITEMS = [
  "Everything in the Public Demo",
  "CTGAN and TVAE deep tabular generators",
  "Opacus experimental DP-VAE & cumulative accounting",
  "Celery distributed background workers",
  "MLflow experiment tracking & model registry",
  "Ollama + LangGraph multi-agent AI Copilot & MLOps",
];

export function LandingPage() {
  const { user, loading } = useAuth();
  const [activePreview, setActivePreview] = useState(0);
  const isAuthenticated = !loading && Boolean(user);
  const currentStep = PREVIEW_STEPS[activePreview];

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-[#0F172A]">
      <LandingNavbar />

      <main>
        {/* Hero */}
        <section className="border-b border-[#E2E8F0] bg-gradient-to-b from-white to-[#F8FAFC]">
          <div className="mx-auto grid max-w-[1240px] items-center gap-10 px-4 py-14 sm:px-6 sm:py-20 lg:grid-cols-12 lg:px-8">
            <div className="sf-fade-up space-y-6 lg:col-span-7">
              <div className="inline-flex items-center gap-2 rounded-full border border-[#087F6B]/20 bg-[#087F6B]/10 px-3.5 py-1 text-xs font-semibold tracking-wide text-[#087F6B]">
                <span className="h-2 w-2 rounded-full bg-[#20C9B0]" />
                SYNTHETIC DATA INTELLIGENCE PLATFORM
              </div>

              <h1 className="text-3xl font-extrabold tracking-tight text-[#0F172A] sm:text-5xl sm:leading-[1.12]">
                Engineer Synthetic Data.{" "}
                <span className="text-[#087F6B]">Evaluate Trust.</span>{" "}
                Enable Innovation.
              </h1>

              <p className="max-w-2xl text-base leading-relaxed text-[#64748B] sm:text-lg">
                Generate realistic synthetic datasets, evaluate statistical
                fidelity, measure downstream utility and analyze privacy risks
                through one integrated platform.
              </p>

              <div className="flex flex-wrap items-center gap-3.5 pt-1">
                <Link
                  href={isAuthenticated ? "/dashboard" : "/register"}
                  className="inline-flex items-center gap-2 rounded-xl bg-[#087F6B] px-5 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-[#066656]"
                >
                  <span>Explore Platform</span>
                  <ArrowRight className="h-4 w-4" />
                </Link>
                <a
                  href="#architecture"
                  className="inline-flex items-center gap-2 rounded-xl border border-[#E2E8F0] bg-white px-5 py-3 text-sm font-semibold text-[#0F172A] shadow-sm transition hover:border-[#087F6B]/40 hover:bg-[#F8FAFC]"
                >
                  View Architecture
                </a>
              </div>

              <div className="flex flex-wrap items-center gap-x-6 gap-y-2 pt-2 text-xs text-[#64748B]">
                <span className="inline-flex items-center gap-1.5">
                  <CheckCircle2 className="h-3.5 w-3.5 text-[#087F6B]" />
                  Interactive Public Demo on Vercel
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <CheckCircle2 className="h-3.5 w-3.5 text-[#087F6B]" />
                  Full Docker Stack with Celery, MLflow &amp; Copilot
                </span>
              </div>
            </div>

            {/* Right: Honest Interactive Platform Overview */}
            <div className="sf-fade-up-delay lg:col-span-5">
              <div className="rounded-[18px] border border-[#E2E8F0] bg-white p-6 shadow-sm">
                <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-4">
                  <div>
                    <p className="text-xs font-semibold uppercase tracking-wider text-[#64748B]">
                      Platform Overview
                    </p>
                    <h2 className="mt-0.5 text-base font-bold text-[#0F172A]">
                      End-to-End Pipeline
                    </h2>
                  </div>
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-[#20C9B0]/40 bg-[#20C9B0]/15 px-3 py-1 text-xs font-medium text-[#065F50]">
                    Interactive demo
                  </span>
                </div>

                {/* Step Switcher */}
                <div className="mt-4 grid grid-cols-3 gap-2">
                  {PREVIEW_STEPS.map((step, idx) => {
                    const active = idx === activePreview;
                    return (
                      <button
                        key={step.id}
                        type="button"
                        onClick={() => setActivePreview(idx)}
                        className={`rounded-xl border px-3 py-2.5 text-left transition ${
                          active
                            ? "border-[#087F6B] bg-[#087F6B]/10 text-[#087F6B]"
                            : "border-[#E2E8F0] bg-[#F8FAFC] text-[#64748B] hover:border-[#087F6B]/30 hover:text-[#0F172A]"
                        }`}
                      >
                        <span className="block text-[11px] font-bold">
                          {step.id}
                        </span>
                        <span className="block text-xs font-semibold">
                          {step.label}
                        </span>
                      </button>
                    );
                  })}
                </div>

                {/* Selected Step Detail */}
                <div className="mt-4 rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-4">
                  <p className="text-sm font-semibold text-[#0F172A]">
                    {currentStep.title}
                  </p>
                  <p className="mt-1 text-xs leading-relaxed text-[#64748B]">
                    {currentStep.description}
                  </p>
                  <p className="mt-2.5 inline-flex items-center rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1 text-[11px] font-medium text-[#087F6B]">
                    {currentStep.demoBadge}
                  </p>
                </div>

                {/* 4 Pillar Summary */}
                <div className="mt-4 grid grid-cols-2 gap-2.5">
                  <div className="rounded-xl border border-[#E2E8F0] p-3">
                    <Sparkles className="h-4 w-4 text-[#087F6B]" />
                    <p className="mt-1.5 text-xs font-semibold text-[#0F172A]">
                      Synthetic Generation
                    </p>
                    <p className="mt-0.5 text-[11px] text-[#64748B]">
                      Structured tabular datasets.
                    </p>
                  </div>
                  <div className="rounded-xl border border-[#E2E8F0] p-3">
                    <BarChart3 className="h-4 w-4 text-[#087F6B]" />
                    <p className="mt-1.5 text-xs font-semibold text-[#0F172A]">
                      Fidelity &amp; Utility
                    </p>
                    <p className="mt-0.5 text-[11px] text-[#64748B]">
                      Statistical quality &amp; TSTR.
                    </p>
                  </div>
                  <div className="rounded-xl border border-[#E2E8F0] p-3">
                    <ShieldCheck className="h-4 w-4 text-[#087F6B]" />
                    <p className="mt-1.5 text-xs font-semibold text-[#0F172A]">
                      Privacy Evaluation
                    </p>
                    <p className="mt-0.5 text-[11px] text-[#64748B]">
                      Empirical risk &amp; attacks.
                    </p>
                  </div>
                  <div className="rounded-xl border border-[#E2E8F0] p-3">
                    <Bot className="h-4 w-4 text-[#087F6B]" />
                    <p className="mt-1.5 text-xs font-semibold text-[#0F172A]">
                      AI Intelligence
                    </p>
                    <p className="mt-0.5 text-[11px] text-[#64748B]">
                      Multi-agent analysis (full).
                    </p>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Platform Capabilities */}
        <section id="platform" className="py-16 sm:py-20">
          <div className="mx-auto max-w-[1240px] px-4 sm:px-6 lg:px-8">
            <div className="max-w-2xl">
              <p className="text-xs font-semibold uppercase tracking-wider text-[#087F6B]">
                Platform Capabilities
              </p>
              <h2 className="mt-2 text-2xl font-bold tracking-tight text-[#0F172A] sm:text-3xl">
                Built for measurable synthetic data quality and privacy analysis
              </h2>
              <p className="mt-2.5 text-sm leading-relaxed text-[#64748B] sm:text-base">
                Every workflow tracks dataset lineage and separates lightweight
                serverless demo capabilities from full self-hosted training
                services.
              </p>
            </div>

            <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
              {CAPABILITIES.map((cap) => {
                const Icon = cap.icon;
                return (
                  <div
                    key={cap.title}
                    className="flex flex-col justify-between rounded-2xl border border-[#E2E8F0] bg-white p-6 shadow-sm transition duration-200 hover:-translate-y-0.5 hover:border-[#087F6B]/30 hover:shadow-md"
                  >
                    <div>
                      <div className="flex items-center justify-between gap-2">
                        <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#087F6B]/10 text-[#087F6B]">
                          <Icon className="h-5 w-5" />
                        </span>
                        <span className="rounded-full border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-0.5 text-[11px] font-medium text-[#64748B]">
                          {cap.badge}
                        </span>
                      </div>
                      <h3 className="mt-4 text-base font-semibold text-[#0F172A]">
                        {cap.title}
                      </h3>
                      <p className="mt-1.5 text-xs leading-relaxed text-[#64748B]">
                        {cap.description}
                      </p>
                    </div>

                    <ul className="mt-5 space-y-2 border-t border-[#E2E8F0] pt-4 text-xs">
                      {cap.items.map((item) => (
                        <li key={item.label} className="space-y-0.5">
                          <div className="font-medium text-[#0F172A]">
                            {item.label}
                          </div>
                          <div className="text-[11px] text-[#087F6B]">
                            {item.mode}
                          </div>
                        </li>
                      ))}
                    </ul>
                  </div>
                );
              })}
            </div>

            {/* Public Demo vs Full Platform Comparison */}
            <div className="mt-12 grid gap-6 lg:grid-cols-2">
              <div className="rounded-2xl border border-[#E2E8F0] bg-white p-6 shadow-sm">
                <div className="flex items-center justify-between gap-3">
                  <div>
                    <h3 className="text-base font-bold text-[#0F172A]">
                      SYNTHFORGE Public Demo
                    </h3>
                    <p className="text-xs text-[#64748B]">
                      Serverless Vercel deployment · Synchronous execution
                    </p>
                  </div>
                  <span className="rounded-full border border-[#20C9B0]/40 bg-[#20C9B0]/15 px-3 py-1 text-xs font-medium text-[#065F50]">
                    Live on Vercel
                  </span>
                </div>
                <ul className="mt-5 space-y-2.5 text-sm text-[#1E293B]">
                  {PUBLIC_DEMO_ITEMS.map((item) => (
                    <li key={item} className="flex items-start gap-2.5">
                      <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-[#087F6B]" />
                      <span className="text-xs sm:text-sm">{item}</span>
                    </li>
                  ))}
                </ul>
              </div>

              <div className="rounded-2xl border border-[#087F6B]/25 bg-white p-6 shadow-sm">
                <div className="flex items-center justify-between gap-3">
                  <div>
                    <h3 className="text-base font-bold text-[#0F172A]">
                      SYNTHFORGE Full Platform
                    </h3>
                    <p className="text-xs text-[#64748B]">
                      Self-hosted Docker Compose · Full ML &amp; MLOps stack
                    </p>
                  </div>
                  <span className="rounded-full border border-[#087F6B]/25 bg-[#087F6B]/10 px-3 py-1 text-xs font-medium text-[#087F6B]">
                    Docker Deployment
                  </span>
                </div>
                <ul className="mt-5 space-y-2.5 text-sm text-[#1E293B]">
                  {FULL_PLATFORM_ITEMS.map((item) => (
                    <li key={item} className="flex items-start gap-2.5">
                      <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-[#087F6B]" />
                      <span className="text-xs sm:text-sm">{item}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          </div>
        </section>

        {/* Workflow */}
        <section
          id="workflow"
          className="border-y border-[#E2E8F0] bg-white py-16 sm:py-20"
        >
          <div className="mx-auto max-w-[1240px] px-4 sm:px-6 lg:px-8">
            <div className="max-w-2xl">
              <p className="text-xs font-semibold uppercase tracking-wider text-[#087F6B]">
                Workflow
              </p>
              <h2 className="mt-2 text-2xl font-bold tracking-tight text-[#0F172A] sm:text-3xl">
                From raw CSV to evaluated synthetic data
              </h2>
            </div>

            <div className="relative mt-10 grid gap-5 md:grid-cols-5">
              {/* Connecting line on desktop */}
              <div
                aria-hidden="true"
                className="pointer-events-none absolute left-10 right-10 top-8 hidden h-0.5 bg-gradient-to-r from-[#087F6B]/30 via-[#20C9B0]/60 to-[#087F6B]/30 md:block"
              />

              {WORKFLOW_STEPS.map((item) => {
                const Icon = item.icon;
                return (
                  <div
                    key={item.step}
                    className="relative rounded-2xl border border-[#E2E8F0] bg-[#F8FAFC] p-5 transition hover:border-[#087F6B]/40 hover:bg-white hover:shadow-sm"
                  >
                    <div className="flex items-center justify-between">
                      <span className="flex h-10 w-10 items-center justify-center rounded-xl border border-[#E2E8F0] bg-white text-[#087F6B] shadow-sm">
                        <Icon className="h-4 w-4" />
                      </span>
                      <span className="text-xs font-bold text-[#64748B]">
                        {item.step}
                      </span>
                    </div>
                    <h3 className="mt-4 text-sm font-semibold text-[#0F172A]">
                      {item.title}
                    </h3>
                    <p className="mt-1.5 text-xs leading-relaxed text-[#64748B]">
                      {item.description}
                    </p>
                  </div>
                );
              })}
            </div>
          </div>
        </section>

        {/* Architecture & Technology Stack */}
        <section id="architecture" className="py-16 sm:py-20">
          <div className="mx-auto max-w-[1240px] px-4 sm:px-6 lg:px-8">
            <div className="max-w-2xl">
              <p className="text-xs font-semibold uppercase tracking-wider text-[#087F6B]">
                Architecture &amp; Stack
              </p>
              <h2 className="mt-2 text-2xl font-bold tracking-tight text-[#0F172A] sm:text-3xl">
                Modular architecture designed for isolation and reproducibility
              </h2>
              <p className="mt-2.5 text-sm leading-relaxed text-[#64748B] sm:text-base">
                Clean separation between the Next.js interface, FastAPI control
                plane, Python ML engine, and background worker infrastructure.
              </p>
            </div>

            <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
              {ARCHITECTURE_LAYERS.map((arch) => {
                const Icon = arch.icon;
                return (
                  <div
                    key={arch.layer}
                    className="rounded-2xl border border-[#E2E8F0] bg-white p-6 shadow-sm"
                  >
                    <div className="flex items-center gap-3">
                      <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#087F6B]/10 text-[#087F6B]">
                        <Icon className="h-4 w-4" />
                      </span>
                      <h3 className="text-base font-semibold text-[#0F172A]">
                        {arch.layer}
                      </h3>
                    </div>
                    <p className="mt-3 text-xs leading-relaxed text-[#64748B]">
                      {arch.summary}
                    </p>
                    <div className="mt-4 flex flex-wrap gap-1.5">
                      {arch.stack.map((tech) => (
                        <span
                          key={tech}
                          className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1 text-[11px] font-medium text-[#0F172A]"
                        >
                          {tech}
                        </span>
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </section>

        {/* Security & Privacy */}
        <section
          id="about"
          className="border-t border-[#E2E8F0] bg-white py-16 sm:py-20"
        >
          <div className="mx-auto max-w-[1240px] px-4 sm:px-6 lg:px-8">
            <div className="grid gap-8 lg:grid-cols-12 lg:items-center">
              <div className="space-y-4 lg:col-span-6">
                <p className="text-xs font-semibold uppercase tracking-wider text-[#087F6B]">
                  Security &amp; Privacy
                </p>
                <h2 className="text-2xl font-bold tracking-tight text-[#0F172A] sm:text-3xl">
                  Multi-tenant controls and transparent privacy boundaries
                </h2>
                <p className="text-sm leading-relaxed text-[#64748B]">
                  SYNTHFORGE enforces organization-scoped authorization across
                  datasets, runs, and storage artifacts, while clearly
                  distinguishing empirical privacy metrics from formal
                  Differential Privacy guarantees.
                </p>
              </div>

              <div className="grid gap-4 sm:grid-cols-2 lg:col-span-6">
                <div className="rounded-2xl border border-[#E2E8F0] bg-[#F8FAFC] p-5">
                  <Lock className="h-4 w-4 text-[#087F6B]" />
                  <h3 className="mt-2.5 text-sm font-semibold text-[#0F172A]">
                    Tenant Isolation &amp; Auth
                  </h3>
                  <p className="mt-1 text-xs leading-relaxed text-[#64748B]">
                    Organization-level RBAC, Argon2 password hashing, HttpOnly
                    JWT cookies, Redis token revocation, and CSRF checks.
                  </p>
                </div>
                <div className="rounded-2xl border border-[#E2E8F0] bg-[#F8FAFC] p-5">
                  <Database className="h-4 w-4 text-[#087F6B]" />
                  <h3 className="mt-2.5 text-sm font-semibold text-[#0F172A]">
                    Protected Artifact Storage
                  </h3>
                  <p className="mt-1 text-xs leading-relaxed text-[#64748B]">
                    Server-side storage abstraction with organization-prefixed
                    keys and path-traversal validation.
                  </p>
                </div>
                <div className="rounded-2xl border border-[#E2E8F0] bg-[#F8FAFC] p-5">
                  <BarChart3 className="h-4 w-4 text-[#087F6B]" />
                  <h3 className="mt-2.5 text-sm font-semibold text-[#0F172A]">
                    Fidelity &amp; Utility Evaluation
                  </h3>
                  <p className="mt-1 text-xs leading-relaxed text-[#64748B]">
                    Quantitative distribution similarity and TSTR vs TRTR
                    downstream task benchmarking.
                  </p>
                </div>
                <div className="rounded-2xl border border-[#E2E8F0] bg-[#F8FAFC] p-5">
                  <ShieldCheck className="h-4 w-4 text-[#087F6B]" />
                  <h3 className="mt-2.5 text-sm font-semibold text-[#0F172A]">
                    Empirical Privacy Risk
                  </h3>
                  <p className="mt-1 text-xs leading-relaxed text-[#64748B]">
                    MIA, DCR, and attribute inference metrics; evaluation scores
                    alone do not establish formal DP certification.
                  </p>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Bottom CTA */}
        <section className="py-16">
          <div className="mx-auto max-w-[1240px] px-4 sm:px-6 lg:px-8">
            <div className="flex flex-col items-start justify-between gap-6 rounded-2xl border border-[#087F6B]/20 bg-white p-8 shadow-sm md:flex-row md:items-center">
              <div className="space-y-1.5">
                <h2 className="text-xl font-bold text-[#0F172A] sm:text-2xl">
                  Ready to explore SYNTHFORGE?
                </h2>
                <p className="text-sm text-[#64748B]">
                  Create a workspace account to upload CSV datasets, generate
                  synthetic data, and inspect fidelity, utility, and privacy
                  reports.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <Link
                  href={isAuthenticated ? "/dashboard" : "/register"}
                  className="inline-flex items-center gap-2 rounded-xl bg-[#087F6B] px-5 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-[#066656]"
                >
                  <span>Launch Platform</span>
                  <ArrowRight className="h-4 w-4" />
                </Link>
                {!isAuthenticated && (
                  <Link
                    href="/login"
                    className="inline-flex items-center rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] px-5 py-3 text-sm font-semibold text-[#0F172A] transition hover:bg-slate-100"
                  >
                    Sign In
                  </Link>
                )}
              </div>
            </div>
          </div>
        </section>
      </main>

      {/* Footer */}
      <footer className="border-t border-[#E2E8F0] bg-white py-8">
        <div className="mx-auto flex max-w-[1240px] flex-col items-start justify-between gap-4 px-4 text-xs text-[#64748B] sm:flex-row sm:items-center sm:px-6 lg:px-8">
          <div className="flex items-center gap-2.5">
            <img
              src="/logo.jpg"
              alt="SYNTHFORGE logo"
              className="h-6 w-6 rounded-md object-cover"
            />
            <span>
              © {new Date().getFullYear()} SYNTHFORGE. Synthetic Data
              Intelligence Platform.
            </span>
          </div>
          <div className="flex items-center gap-5">
            <a
              href="https://github.com/Nimalan07/synthforge"
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 font-medium text-[#0F172A] transition hover:text-[#087F6B]"
            >
              <GitBranch className="h-3.5 w-3.5" />
              <span>GitHub Repository</span>
            </a>
            <Link
              href="/login"
              className="font-medium text-[#64748B] transition hover:text-[#0F172A]"
            >
              Sign In
            </Link>
            <Link
              href="/register"
              className="font-medium text-[#64748B] transition hover:text-[#0F172A]"
            >
              Register
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
