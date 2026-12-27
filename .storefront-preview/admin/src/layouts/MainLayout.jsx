import { useEffect, useState } from 'react';
import { ArrowUpRight, Moon, Sun } from 'lucide-react';
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom';
import '../pages/Public/marketing.css';

const links = [
  ['Home', '/'], ['Features', '/features'], ['How It Works', '/features#how-it-works'],
  ['For Customers', '/apps#customer-app'], ['For Shop Owners', '/apps#owner-app'],
  ['Our Apps', '/apps'], ['About', '/about'],
];

function Brand() {
  return <Link to="/" className="sg-brand"><img src="/branding/shopgenie-horizontal.webp" width="156" height="35" alt="ShopGenie" /></Link>;
}

export default function MainLayout() {
  const { pathname, hash } = useLocation();
  const [menu, setMenu] = useState(false);
  const [dark, setDark] = useState(() => localStorage.getItem('shopgenie_public_theme') === 'dark');

  useEffect(() => {
    const frame = requestAnimationFrame(() => {
      if (hash) document.getElementById(hash.slice(1))?.scrollIntoView({ behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' });
      else window.scrollTo(0, 0);
    });
    return () => cancelAnimationFrame(frame);
  }, [pathname, hash]);

  function toggleTheme() {
    localStorage.setItem('shopgenie_public_theme', dark ? 'light' : 'dark');
    setDark(!dark);
  }

  return (
    <div className="sg-site" data-theme={dark ? 'dark' : 'light'}>
      <a className="sg-skip" href="#main-content">Skip to content</a>
      <header className="sg-header" onKeyDown={(event) => {
        if (event.key === 'Escape' && menu) {
          setMenu(false);
          document.getElementById('sg-menu-toggle')?.focus();
        }
      }}>
        <div className="sg-wrap sg-header-inner">
          <Brand />
          <nav id="sg-navigation" aria-label="Main navigation" className={menu ? 'sg-nav sg-open' : 'sg-nav'}>
            {links.map(([label, url]) => <Link key={url} to={url} onClick={() => setMenu(false)} aria-current={pathname + hash === url ? 'page' : undefined}>{label}</Link>)}
          </nav>
          <div className="sg-actions">
            <button className="sg-icon-button" type="button" onClick={toggleTheme} aria-label={dark ? 'Switch to light mode' : 'Switch to dark mode'} title={dark ? 'Switch to light mode' : 'Switch to dark mode'}>{dark ? <Sun size={19} /> : <Moon size={19} />}</button>
            <NavLink className="sg-button sg-nav-cta" to="/apps">Explore apps <ArrowUpRight size={16} /></NavLink>
            <button id="sg-menu-toggle" className="sg-icon-button sg-menu-button" type="button" onClick={() => setMenu(!menu)} aria-controls="sg-navigation" aria-expanded={menu} aria-label={menu ? 'Close menu' : 'Open menu'}><span className='sg-hamburger' aria-hidden='true'><i /><i /><i /></span></button>
          </div>
        </div>
      </header>
      <main id="main-content" tabIndex={-1}><Outlet /></main>
      <footer className="sg-footer">
        <div className="sg-wrap">
          <div className="sg-footer-grid">
            <div><Brand /><p>Visual product recognition for shoppers and the local stores they visit.</p></div>
            <div><h2>Platform</h2><Link to="/features">Features</Link><Link to="/features#how-it-works">How it works</Link><Link to="/about">About ShopGenie</Link></div>
            <div><h2>Our apps</h2><Link to="/apps#customer-app">Customer App</Link><Link to="/apps#owner-app">Shop Owner App</Link></div>
          </div>
          <div className="sg-footer-end">© {new Date().getFullYear()} ShopGenie</div>
        </div>
      </footer>
    </div>
  );
}
