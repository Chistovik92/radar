import { useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { Activity, Download, LogIn, Radar, ShieldCheck, UserRound, X } from 'lucide-react';

type Props = {
  hydra: boolean;
  eventActive: boolean;
  nodeCount: number;
  onLogoClick: () => void;
  onWhisper: () => void;
};

import { pageContent } from '../content';

// Уровни допуска Щ.И.Т.: от курьера до Совета директоров.
const CLEARANCE_LABELS = [
  'КУРЬЕР',
  'АГЕНТ',
  'ОПЕРАТИВНИК',
  'АНАЛИТИК',
  'РУКОВОДИТЕЛЬ СТАНЦИИ',
  'ДИРЕКТОРАТ',
  'СОВЕТ Щ.И.Т. // УРОВЕНЬ 7',
];

export default function HudOverlay({ hydra, eventActive, nodeCount, onLogoClick, onWhisper }: Props) {
  const [notice, setNotice] = useState(true);
  const [telemetry, setTelemetry] = useState<number[]>([]);
  const clearance = hydra ? 7 : 3;
  const downloads = pageContent('downloads', { client_version: '', client_release_url: '' });
  const downloadUrl = downloads.client_release_url || 'https://github.com/Chistovik92/HydraVPN/releases';
  const downloadLabel = downloads.client_version ? `Скачать ${downloads.client_version}` : 'Скачать';

  return (
    <>
      <header className="topbar">
        <button className="brand-button" onClick={onLogoClick} aria-label="Радар — системный логотип">
          <span className="brand-mark"><Radar size={21} strokeWidth={1.7} /></span>
          <span className="brand-name">РАДАР</span>
          <span className="brand-core">{hydra ? 'ZOLA ALGORITHM' : 'TRISKELION CORE'}</span>
        </button>
        <div className="clearance-cluster">
          <span
            className={`clearance-badge ${hydra ? 'clearance-badge-hydra' : ''}`}
            title={`Щ.И.Т. // уровень допуска ${clearance}: ${CLEARANCE_LABELS[clearance - 1]}`}
          >
            <span className="clearance-dot" />
            SHIELD CLEARANCE LEVEL {clearance}
            <small>{CLEARANCE_LABELS[clearance - 1]}</small>
          </span>
          {hydra && (
            <span className="hydra-glyphs" aria-hidden="true">ᚼ · ᚤ · ᛞ · ᚱ · ᚨ</span>
          )}
        </div>
        <nav className="main-nav" aria-label="Навигация по сайту">
          <a href="#capabilities">Возможности</a>
          <a href="#live">Статус</a>
          <a href="#live">Мой город</a>
          <a href="#pricing">Тарифы</a>
        </nav>
        <div className="entry-actions">
          <a
            className="entry-link entry-link-download"
            href={downloadUrl}
            target="_blank"
            rel="noreferrer noopener"
            aria-label={`Скачать HydraVPN ${downloads.client_version}`}
            title="Скачать HydraVPN из официального релиза GitHub"
          >
            <Download size={15} />{downloadLabel}
          </a>
          <a className="entry-link" href="/login"><UserRound size={15} />Личный кабинет</a>
          <a className="entry-link entry-link-accent" href="/login"><LogIn size={15} />Панель управления</a>
        </div>
      </header>

      <div className="scene-hud" aria-hidden="true">
        <div className="hud-line"><Activity size={13} />{eventActive ? 'ASSIMILATION EVENT' : 'MONITORING ACTIVE'}</div>
        <div className="hud-line"><ShieldCheck size={13} />{nodeCount} ORBITAL NODES</div>
        <div className="hud-line hud-line-quidget"><Radar size={13} />КВАДЖЕТ-КАНАЛ // {hydra ? 'ПЕРЕХВАЧЕН' : 'ЗАЩИЩЁН'}</div>
        <div className="hud-line hud-line-insight">
          ПРОЕКТ: ИНСАЙТ // {hydra ? 'АКТИВЕН' : 'НАБЛЮДЕНИЕ'}
        </div>
        <div className="hud-line hud-line-carrier">
          ХЕЛИКЕРЬЕР // СТАТУС ПОЛЁТА: {hydra ? 'ПЕРЕХВАТ' : 'В ВОЗДУХЕ'}
        </div>
        <div className="hud-line hud-line-branch">ВАРИАНТ РАДАРА #6.1.14 · MULTIVERSE BRANCH</div>
        <span>DRAG TO ORBIT · SCROLL TO EXPLORE</span>
      </div>

      {hydra && (
        <div className="hydra-ribbon" role="status">
          <span className="hydra-glyphs" aria-hidden="true">ᚼ ᚤ ᛞ ᚱ ᚨ</span>
          <span>H.Y.D.R.A. // АССИМИЛЯЦИЯ</span>
          <span>ПРОТОКОЛ ЗИМНИЙ СОЛДАТ · КОД_17</span>
          <span className="hydra-glyphs" aria-hidden="true">ᚼ ᚤ ᛞ ᚱ ᚨ</span>
        </div>
      )}

      {hydra && (
        <button className="whisper-button" onClick={onWhisper}>// WHISPER: ELEVATOR_PROTOCOL</button>
      )}

      <AnimatePresence>
        {hydra && notice && (
          <motion.aside
            className="hydra-notice"
            initial={{ opacity: 0, transform: 'translateY(-12px)' }}
            animate={{ opacity: 1, transform: 'translateY(0px)' }}
            exit={{ opacity: 0, transform: 'translateY(-8px)' }}
            transition={{ duration: 0.24, ease: [0.23, 1, 0.32, 1] }}
            role="alert"
          >
            <button
              className="icon-button"
              aria-label="Закрыть уведомление"
              onClick={() => {
                setNotice(false);
                setTelemetry((current) => [...current, Date.now(), Date.now() + 1].slice(-4));
              }}
            ><X size={16} /></button>
            <small>PROJECT INSIGHT // OVERRIDE · КОД_17</small>
            <strong>CUT OFF ONE HEAD,<br />TWO MORE SHALL TAKE ITS PLACE</strong>
            <span className="hydra-notice-line">H.Y.D.R.A. // АССИМИЛЯЦИЯ УЗЛОВ · ПРОТОКОЛ ЗИМНИЙ СОЛДАТ</span>
          </motion.aside>
        )}
      </AnimatePresence>

      <AnimatePresence>
        {telemetry.map((id, index) => (
          <motion.aside
            key={id}
            className={`telemetry-pop telemetry-pop-${index % 2}`}
            initial={{ opacity: 0, transform: 'translateY(10px) scale(0.97)' }}
            animate={{ opacity: 1, transform: 'translateY(0px) scale(1)' }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.2, ease: [0.23, 1, 0.32, 1] }}
          >
            <button className="icon-button" aria-label="Закрыть телеметрию" onClick={() => setTelemetry((items) => items.filter((item) => item !== id))}><X size={14} /></button>
            <small>TELEMETRY MIRROR {String(index + 1).padStart(2, '0')}</small>
            <code>NODE_REPLICATION :: ALPHA/OMEGA<br />INSIGHT_STATUS :: UNBOUND<br />CODENAME :: WINTER_SOLDIER / CODE_17</code>
          </motion.aside>
        ))}
      </AnimatePresence>
    </>
  );
}
