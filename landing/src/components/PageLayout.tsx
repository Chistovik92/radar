import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Radar, ShieldCheck } from 'lucide-react';
import ZolaTerminal from './ZolaTerminal';
import { readConfig } from '../content';

interface PageLayoutProps {
  children: React.ReactNode;
  version?: string;
}

const HYDRA_GLYPHS = 'ᚼ ᚤ ᛞ ᚱ ᚨ';

export default function PageLayout({ children, version }: PageLayoutProps) {
  // Версия берётся из #radar-config (как и в App.tsx), чтобы футер не
  // отставал от номера релиза при следующем бапе: раньше он был константой.
  const resolvedVersion = version ?? readConfig().version;
  const [hydra, setHydra] = useState(false);
  const [logoClicks, setLogoClicks] = useState(0);
  const [terminalOpen, setTerminalOpen] = useState(false);
  const logoClickTimer = useRef<NodeJS.Timeout | null>(null);

  const handleHydra = useCallback(() => {
    setHydra(true);
  }, []);

  const handleLogoClick = useCallback(() => {
    setLogoClicks((prev) => prev + 1);
    if (logoClickTimer.current) clearTimeout(logoClickTimer.current);
    logoClickTimer.current = setTimeout(() => setLogoClicks(0), 2000);
  }, []);

  useEffect(() => {
    if (logoClicks >= 3) {
      handleHydra();
      setLogoClicks(0);
    }
  }, [logoClicks, handleHydra]);

  const handleWhisper = useCallback(() => {
    setHydra(false);
  }, []);

  useEffect(() => {
    document.documentElement.dataset.hydra = hydra ? 'active' : 'inactive';
  }, [hydra]);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === '`' && e.ctrlKey) {
        e.preventDefault();
        setTerminalOpen((prev) => !prev);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, []);

  const clearance = hydra ? 7 : 3;

  return (
    <div className={`page-layout ${hydra ? 'hydra-mode' : ''}`}>
      <header className="page-header">
        <nav className="page-nav">
          <Link to="/" className="logo-link" onClick={handleLogoClick} aria-label="Радар — Щ.И.Т. / 5 кликов активируют Г.И.Д.Р.А.">
            <Radar
              size={24}
              style={{ cursor: 'pointer', minWidth: 44, minHeight: 44 }}
              aria-hidden="true"
            />
            <span>РАДАР</span>
            {hydra && <span className="hydra-glyphs hydra-glyphs-inline" aria-hidden="true">{HYDRA_GLYPHS}</span>}
          </Link>
          <div className="page-nav-meta">
            <span className={`clearance-badge ${hydra ? 'clearance-badge-hydra' : ''}`}>
              <ShieldCheck size={12} />
              SHIELD CLEARANCE LEVEL {clearance}
              <small>{hydra ? 'СОВЕТ Щ.И.Т. // ПЕРЕХВАТ' : 'АНАЛИТИК · ДОПУСК К СВОДКАМ'}</small>
            </span>
            <span className="nav-meta-line">ХЕЛИКЕРЬЕР // СТАТУС ПОЛЁТА: {hydra ? 'ПЕРЕХВАТ' : 'ОРБИТА ПОДТВЕРЖДЕНА'}</span>
          </div>
          <div className="nav-links">
            <Link to="/">Лендинг</Link>
            <Link to="/downloads">Загрузки</Link>
            <Link to="/projects">Проекты</Link>
            <Link to="/pricing">Тарифы</Link>
            <Link to="/support">Поддержка</Link>
            <a href="/privacy">Политика</a>
            <a href="/terms">Соглашение</a>
            <a href="/login">Вход</a>
          </div>
        </nav>
        {hydra && (
          <div className="hydra-ribbon hydra-ribbon-static" role="status">
            <span className="hydra-glyphs" aria-hidden="true">{HYDRA_GLYPHS}</span>
            <span>H.Y.D.R.A. // АССИМИЛЯЦИЯ</span>
            <span>ПРОТОКОЛ ЗИМНИЙ СОЛДАТ · КОД_17</span>
            <span>КВАДЖЕТ-КАНАЛ: СКРЫТЫЙ ДОСТУП</span>
          </div>
        )}
      </header>

      <main className="page-content">
        {children}
      </main>

      <footer className="page-footer">
        <div className="footer-columns">
          <div>
            <strong>Проект</strong>
            <a href="https://github.com/Chistovik92/radar" target="_blank" rel="noreferrer noopener">GitHub репозиторий</a>
            <a href="https://github.com/Chistovik92/radar/releases" target="_blank" rel="noreferrer noopener">Релизы</a>
          </div>
          <div>
            <strong>Документы</strong>
            <a href="/privacy">Политика конфиденциальности</a>
            <a href="/terms">Пользовательское соглашение</a>
            <Link to="/support">Поддержка</Link>
            <Link to="/pricing">Тарифы и цены</Link>
          </div>
          <div>
            <strong>Приложения</strong>
            <Link to="/downloads">Загрузки</Link>
            <Link to="/projects">Наши проекты</Link>
            <a href="https://github.com/Chistovik92/HydraVPN" target="_blank" rel="noreferrer noopener">HydraVPN</a>
            <a href="https://github.com/Chistovik92/HydraVPNforRouters" target="_blank" rel="noreferrer noopener">HydraVPN for Routers</a>
          </div>
          <div>
            <strong>Бот и каналы</strong>
            <a href="https://t.me/SecretHeroBot" target="_blank" rel="noreferrer noopener">@SecretHeroBot</a>
            <a href="https://t.me/SecretHeroSupport" target="_blank" rel="noreferrer noopener">Поддержка (@SecretHeroSupport)</a>
          </div>
          <div>
            <strong>Технически</strong>
            <p>Python 3.11+ · aiohttp · aiogram</p>
            <p>SQLite / PostgreSQL (asyncpg)</p>
            <p>Docker · Caddy · systemd</p>
            <p>ARM (RK3318) / x64</p>
          </div>
          <div className="footer-intelligence">
            <strong>Архив веток</strong>
            <p>ВАРИАНТ РАДАРА #{resolvedVersion} · MULTIVERSE BRANCH</p>
            <p>TVA / АРХИВ ВЕТОК · КВАДЖЕТ-КАНАЛ</p>
            <p>ПРОЕКТ: ИНСАЙТ · ХЕЛИКЕРЬЕР // СТАТУС ПОЛЁТА</p>
            {hydra && <p className="hydra-footer-line">{HYDRA_GLYPHS} · H.Y.D.R.A. // АССИМИЛЯЦИЯ · КОД_17</p>}
          </div>
        </div>
        <div className="footer-bottom">
          <span>Радар v{resolvedVersion} · <a href="https://github.com/Chistovik92/radar/blob/main/LICENSE" target="_blank" rel="noreferrer noopener">GPL-3.0</a> · Автор: <a href="https://github.com/Chistovik92" target="_blank" rel="noreferrer noopener">SecretHero</a> · mekbuda</span>
          <span className="footer-branch-tag">Щ.И.Т. / RADAR INTELLIGENCE DIVISION · ВАРИАНТ #{resolvedVersion}</span>
        </div>
      </footer>

      {hydra && (
        <button
          className="whisper-button"
          onClick={handleWhisper}
          aria-label="Вернуть контроль Щ.И.Т."
        >
          <span className="hydra-glyphs" aria-hidden="true">{HYDRA_GLYPHS}</span>
          // WHISPER: ELEVATOR_PROTOCOL · ПРОТОКОЛ ЗИМНИЙ СОЛДАТ / КОД_17
        </button>
      )}

      {terminalOpen && (
        <ZolaTerminal
          hydra={hydra}
          onHydra={handleHydra}
        />
      )}
    </div>
  );
}
