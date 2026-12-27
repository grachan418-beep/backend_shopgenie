import React, { useEffect, useState } from 'react';
import { ArrowUpRight, Package, RefreshCw, Store, Users } from 'lucide-react';
import { adminApi } from '../../services/adminApi';

const number = (value) => Number.isInteger(value) ? value.toLocaleString() : '—';

function Summary({ title, icon: Icon, items, action, onOpen }) {
  return (
    <section className="flex h-full flex-col rounded-xl border border-slate-800 bg-slate-900 p-5">
      <div className="flex items-center gap-3">
        <Icon className="h-5 w-5 text-indigo-300" aria-hidden="true" />
        <h2 className="font-semibold text-white">{title}</h2>
      </div>
      <dl className="my-4 divide-y divide-slate-800">
        {items.map(([label, value]) => (
          <div key={label} className="flex items-center justify-between gap-4 py-2.5">
            <dt className="text-sm text-slate-300">{label}</dt>
            <dd className="font-semibold tabular-nums text-white">{number(value)}</dd>
          </div>
        ))}
      </dl>
      <button onClick={onOpen} className="mt-auto inline-flex items-center gap-1.5 self-start text-sm font-medium text-indigo-300 hover:text-indigo-100">
        {action}<ArrowUpRight className="h-4 w-4" aria-hidden="true" />
      </button>
    </section>
  );
}

export default function DashboardSection({ onNavigate }) {
  const [summary, setSummary] = useState({ data: null, loading: true, failed: false });
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    let active = true;
    adminApi.getDashboard().then(({ data }) => {
      if (active) setSummary({ data, loading: false, failed: false });
    }).catch(() => {
      if (active) setSummary({ data: null, loading: false, failed: true });
    });
    return () => { active = false; };
  }, [revision]);

  const { data, loading, failed } = summary;
  const userCounts = ['customers', 'owners', 'workers', 'developers'].map((role) => data?.users?.[role]);
  const total = userCounts.every(Number.isInteger) ? userCounts.reduce((sum, count) => sum + count, 0) : null;

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-slate-800 pb-5">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">Platform overview</h1>
          <p className="mt-1 text-sm text-slate-400">Live accounts, shops and catalog for the Owner and Customer apps.</p>
        </div>
        <button
          className="inline-flex items-center gap-2 rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 hover:bg-slate-800 disabled:opacity-50"
          disabled={loading}
          onClick={() => { setSummary({ data, loading: true, failed: false }); setRevision((value) => value + 1); }}
        >
          <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
          Refresh
        </button>
      </header>
      <div role="status" className="text-sm text-slate-400">
        {loading ? 'Loading platform totals…' : failed ? 'Platform totals are unavailable. Try refreshing.' : 'Source: Django platform summary'}
      </div>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        <Summary title="Accounts" icon={Users} action="Manage accounts" onOpen={() => onNavigate('users')}
          items={[[ 'Registered users', total ], ['Customers', data?.users?.customers], ['Shop owners', data?.users?.owners], ['Workers', data?.users?.workers], ['Administrators', data?.users?.developers]]} />
        <Summary title="Shops" icon={Store} action="Review shops" onOpen={() => onNavigate('shops')}
          items={[[ 'Registered shops', data?.shops?.total ], ['Published', data?.shops?.published], ['Pending approval', data?.shops?.pending], ['Suspended or rejected', data?.shops?.suspended], ['Draft', data?.shops?.draft]]} />
        <Summary title="Products" icon={Package} action="Review catalog" onOpen={() => onNavigate('products')}
          items={[[ 'Registered products', data?.products?.total ], ['Published', data?.products?.published], ['Draft', data?.products?.draft], ['Archived', data?.products?.archived]]} />
      </div>
      <section className="rounded-xl border border-slate-800 bg-slate-900 p-5">
        <h2 className="font-semibold text-white">Customer discovery</h2>
        <p className="mt-2 text-sm text-slate-400">Review published shops and map visibility in Shops, and product status, price and stock in Catalog. Nearby results depend on the customer’s location. Use AI &amp; diagnostics to check the shared recognition service.</p>
        <button onClick={() => onNavigate('health')} className="mt-3 inline-flex items-center gap-1.5 text-sm font-medium text-indigo-300 hover:text-indigo-100">
          Open AI &amp; diagnostics <ArrowUpRight className="h-4 w-4" aria-hidden="true" />
        </button>
      </section>
    </div>
  );
}
