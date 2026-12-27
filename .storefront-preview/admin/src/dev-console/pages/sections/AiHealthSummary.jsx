import React, { useEffect, useState } from 'react';

const readiness = (value) => value === true ? 'Ready' : value === false ? 'Unavailable' : 'Not reported';
const count = (value) => Number.isInteger(value) ? value.toLocaleString() : 'Not reported';

export default function AiHealthSummary() {
  const [state, setState] = useState({ loading: true, report: null });
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 6000);
    const url = import.meta.env.VITE_AI_HEALTH_URL || (import.meta.env.DEV ? 'http://127.0.0.1:8001/health' : '');
    if (!url) {
      setState({ loading: false, report: null });
      clearTimeout(timeout);
      return;
    }
    let active = true;
    fetch(url, { signal: controller.signal, credentials: 'omit' })
      .then((response) => {
        if (!response.ok) throw new Error('Unavailable');
        return response.json();
      })
      .then((data) => {
        if (data?.service !== 'ShopGenie AI Scanning Service') throw new Error('Invalid response');
        if (active) setState({ loading: false, report: data });
      })
      .catch(() => { if (active) setState({ loading: false, report: null }); })
      .finally(() => clearTimeout(timeout));
    return () => { active = false; controller.abort(); clearTimeout(timeout); };
  }, [revision]);

  const { loading, report } = state;
  const vectors = report?.index_vectors;
  const metrics = [
    ['AI service', loading ? 'Checking…' : report ? (report.status === 'healthy' ? 'Available' : 'Check service') : 'Unavailable'],
    ['YOLO', readiness(report?.models_loaded?.detector)],
    ['OpenCLIP', readiness(report?.models_loaded?.embedder)],
    ['FAISS index', !Number.isInteger(vectors) ? 'Not reported' : vectors > 0 ? 'Vectors available' : 'Empty'],
    ['Indexed products', count(report?.products_indexed)],
    ['Indexed vectors', count(vectors)],
    ['OCR', readiness(report?.models_loaded?.ocr)],
    ['Reference image count', 'Not reported'],
    ['Enrollment failures', 'Not reported'],
  ];

  return (
    <section className="mb-5 rounded-xl border border-slate-800 bg-slate-900 p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-semibold text-white">Shared AI recognition</h2>
        <button className="rounded-lg border border-slate-700 px-3 py-2 text-xs text-slate-200 hover:bg-slate-800 disabled:opacity-50" disabled={loading}
          onClick={() => { setState({ loading: true, report: null }); setRevision((value) => value + 1); }}>
          Check again
        </button>
      </div>
      <dl className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3" aria-live="polite">
        {metrics.map(([label, value]) => (
          <div key={label} className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
            <dt className="text-xs text-slate-400">{label}</dt>
            <dd className="mt-1 text-sm font-medium text-white">{value}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
