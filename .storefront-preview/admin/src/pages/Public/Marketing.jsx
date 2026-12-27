import { useEffect, useRef, useState } from 'react';
import { ArrowRight, ArrowUpRight, Camera, Check, MapPin, ScanLine, Store, Tags, Layers3, Box, Receipt, Users, Search, PackageCheck } from 'lucide-react';
import { Link } from 'react-router-dom';

const customer = {
  id: 'customer-app', name: 'Customer App', intro: 'Find the right product, closer to you.',
  description: 'Start with a product in front of you. See which nearby shops carry it, compare prices and check availability before you go.',
  image: '/marketing/customer.webp', alt: 'Shopper examining a packaged product in a local grocery shop',
  features: [[Camera, 'Camera-based product recognition'], [Search, 'Product search and discovery'], [Tags, 'Price and availability comparison'], [MapPin, 'Shop locations and distances']],
  steps: ['Scan a product', 'Get an AI match', 'Find nearby shops', 'Compare prices and availability', 'Visit your selected shop'],
};
const owner = {
  id: 'owner-app', name: 'Shop Owner App', intro: 'Run your shop smarter.',
  description: 'Find items in your own catalog at the counter, then use the same app to manage inventory, workers and billing.',
  image: '/marketing/owner.webp', alt: 'Local shopkeeper working at a grocery counter',
  features: [[ScanLine, 'AI product identification for billing'], [Box, 'Product and inventory management'], [Receipt, 'Digital invoices and sales history'], [Users, 'Worker management']],
  steps: ['Register your shop', 'Complete shop approval', 'Add products and reference photos', 'Identify products with AI', 'Manage billing and inventory'],
};

function Action({ to, children, secondary = false }) {
  return <Link className={secondary ? 'sg-button sg-secondary' : 'sg-button'} to={to}>{children} <ArrowUpRight size={18} aria-hidden="true" /></Link>;
}

function updateLighting(event) {
  if (event.pointerType !== 'mouse' || !window.matchMedia('(hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)').matches) return;
  const { left, top, width, height } = event.currentTarget.getBoundingClientRect();
  event.currentTarget.style.setProperty('--pointer-x', (event.clientX - left) / width);
  event.currentTarget.style.setProperty('--pointer-y', (event.clientY - top) / height);
}

function clearLighting(event) {
  event.currentTarget.style.removeProperty('--pointer-x');
  event.currentTarget.style.removeProperty('--pointer-y');
}

function ScanVisual() {
  const scene = useRef(null);
  const [visible, setVisible] = useState(false);
  const [paused, setPaused] = useState(false);

  useEffect(() => {
    if (!('IntersectionObserver' in window)) return;
    const observer = new IntersectionObserver(([entry]) => setVisible(entry.isIntersecting));
    observer.observe(scene.current);
    return () => observer.disconnect();
  }, []);

  return <figure className="sg-scan-scene" ref={scene} data-visible={visible} data-paused={paused} onPointerMove={updateLighting} onPointerLeave={clearLighting}>
    <div className="sg-scan-visual">
      <div className="sg-scan-art">
        <img src="/marketing/scan.webp" alt="Illustration of a smartphone recognizing an oat milk carton" fetchpriority="high" />
        <div className="sg-scan-target" aria-hidden="true"><i /><i /><i /><i /><b /></div>
      </div>
      <div className="sg-scan-light" aria-hidden="true" />
      <div className="sg-visual-caption">Illustrative scan</div>
      <div className="sg-float sg-float-match"><span><ScanLine size={21} /></span><div><strong>Product match</strong><small>Oat milk · 1 L</small></div></div>
      <div className="sg-float sg-float-shops"><span><MapPin size={20} /></span><div><strong>Nearby shops</strong><small>Compare prices and stock</small></div></div>
      <button type="button" className="sg-scan-control" onClick={() => setPaused(!paused)}>{paused ? 'Play animation' : 'Pause animation'}</button>
    </div>
  </figure>;
}
function AppPreview({ app }) {
  const isCustomer = app.id === customer.id;
  const items = isCustomer
    ? [[ScanLine, 'Scan a product'], [Tags, 'Compare prices'], [MapPin, 'Find nearby shops']]
    : [[ScanLine, 'Identify a product'], [Box, 'Manage inventory'], [Receipt, 'Create an invoice']];

  return <div className="sg-preview-phone" aria-hidden="true">
    <div className="sg-preview-camera" />
    <div className="sg-preview-title"><Store size={17} /> ShopGenie</div>
    <strong>{app.name}</strong>
    <div className="sg-preview-items">{items.map(([Icon, label]) => <div key={label}><Icon size={17} />{label}</div>)}</div>
    <small>App illustration</small>
  </div>;
}

function AppFeature({ app, showcase = false }) {
  return <article id={showcase ? app.id : undefined} className="sg-app-feature">
    <div className="sg-app-image" onPointerMove={updateLighting} onPointerLeave={clearLighting}><img src={app.image} alt={app.alt} loading="lazy" />{showcase && <AppPreview app={app} />}</div>
    <div className="sg-app-content">
      <p className="sg-kicker">{app.name}</p>
      <h2>{app.intro}</h2>
      <p>{app.description}</p>
      <ul className="sg-feature-list">{app.features.map(([Icon, label]) => <li key={label}><Icon size={19} aria-hidden="true" />{label}</li>)}</ul>
      {showcase ? <p className="sg-availability">Public download links are currently unavailable.</p> : <Link className="sg-text-link" to={'/apps#' + app.id}>Explore the {app.name} <ArrowRight size={17} /></Link>}
    </div>
  </article>;
}

function Workflows() {
  return <section className="sg-section sg-band" id="how-it-works"><div className="sg-wrap">
    <p className="sg-kicker">How it works</p><h2>From a scan to the next step.</h2>
    <div className="sg-flow-grid">
      {[customer, owner].map((app) => <article key={app.id} className="sg-flow" onPointerMove={updateLighting} onPointerLeave={clearLighting}>
        <h3>{app.name}</h3>
        <ol>{app.steps.map((step, index) => <li key={step}><span aria-hidden="true">{index + 1}</span>{step}</li>)}</ol>
      </article>)}
    </div>
  </div></section>;
}

function Technology() {
  const steps = [[ScanLine, 'Detect', 'YOLO locates the product in the image.'], [Layers3, 'Compare', 'OpenCLIP describes its appearance and FAISS searches registered reference images.'], [PackageCheck, 'Retrieve', 'Customers see matches from eligible shops. Owners and authorized workers see products from their own shop.']];
  return <section className="sg-section sg-wrap sg-tech">
    <div><p className="sg-kicker">Visual recognition</p><h2>How ShopGenie finds a match.</h2><p>Reference photos help the system distinguish products by appearance. A clear view of the packaging helps it find the right item.</p></div>
    <div className="sg-tech-steps">{steps.map(([Icon, title, description]) => <article key={title}><span><Icon size={22} aria-hidden="true" /></span><div><h3>{title}</h3><p>{description}</p></div></article>)}</div>
  </section>;
}

export function Landing() {
  return <>
    <section className="sg-wrap sg-hero">
      <div className="sg-hero-copy">
        <p className="sg-kicker"><ScanLine size={16} aria-hidden="true" /> AI for local retail</p>
        <h1>Scan smarter.<br /> <em>Shop local.</em></h1>
        <p>Discover products, compare prices and connect with nearby shops. ShopGenie brings intelligent product recognition and smarter retail management together in one platform.</p>
        <div className="sg-cta-row"><Action to="/apps#customer-app">Explore Customer App</Action><Action to="/apps#owner-app" secondary>Explore Owner App</Action></div>
      </div>
      <ScanVisual />
    </section>
    <div className="sg-band sg-summary"><div className="sg-wrap">
      <span><ScanLine size={20} /> Visual product recognition</span><span><MapPin size={20} /> Nearby availability</span><span><Store size={20} /> Tools for local shops</span>
    </div></div>
    <section className="sg-section sg-wrap sg-app-stack"><AppFeature app={customer} /><AppFeature app={owner} /></section>
    <Workflows /><Technology />
  </>;
}

export function Features() {
  return <><section className="sg-wrap sg-page-intro"><p className="sg-kicker">Platform features</p><h1>One scan. Two workflows.</h1><p>Discover products nearby or identify an item in your shop’s own catalog.</p></section>
    <Workflows /><Technology />
  </>;
}

export function Apps() {
  return <><section className="sg-wrap sg-page-intro"><p className="sg-kicker">Our apps</p><h1>ShopGenie for shoppers and retailers.</h1><p>Explore the app built for the way you shop or run your store.</p><img className="sg-showcase-brand" src="/branding/shopgenie-full.webp" width="180" height="180" alt="Official ShopGenie logo" /></section>
    <section className="sg-wrap sg-app-stack sg-showcases"><AppFeature app={customer} showcase /><AppFeature app={owner} showcase /></section></>;
}

export function About() {
  return <><section className="sg-wrap sg-page-intro"><p className="sg-kicker">About ShopGenie</p><h1>Better tools for local retail.</h1><p>ShopGenie helps shoppers find products in nearby stores and gives retailers practical tools for the counter and stockroom.</p><Action to="/apps">Explore the apps</Action></section>
    <section className="sg-band sg-section"><div className="sg-wrap sg-flow-grid">
      <article className="sg-flow"><h2>For shoppers</h2><p><Check size={18} aria-hidden="true" /> Find a product, compare available prices and plan your shop visit.</p></article>
      <article className="sg-flow"><h2>For shop teams</h2><p><Check size={18} aria-hidden="true" /> Use your own catalog for product scans, inventory and billing.</p></article>
    </div></section></>;
}

