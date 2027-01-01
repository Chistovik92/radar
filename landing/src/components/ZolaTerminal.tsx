import { useEffect, useRef, useState } from 'react';
import { TerminalSquare } from 'lucide-react';
import { HYDRA_ACTIVATION_PHRASES, HYDRA_LOGS, NORMAL_LOGS, WINTER_SOLDIER_CODES } from '../data';

const EXTRA_COMMANDS: Record<string, string[]> = {
  '/status': [
    '[SHIELD] CLEARANCE LEVEL 3 :: АНАЛИТИК :: КВАДЖЕТ-КАНАЛ ЗАЩИЩЁН',
    '[HEX] ХЕЛИКЕРЬЕР // СТАТУС ПОЛЁТА: ОРБИТА ПОДТВЕРЖДЕНА',
    '[INSIGHT] ПРОЕКТ: ИНСАЙТ :: НАБЛЮДЕНИЕ БЕЗ АКТИВАЦИИ',
    '[TVA] ВАРИАНТ РАДАРА #6.1.12 :: MULTIVERSE BRANCH ЗАРЕГИСТРИРОВАН',
  ],
  '/hydra': [
    '[ZOLA] H.Y.D.R.A. // АССИМИЛЯЦИЯ :: ЗАПРОС КАНАЛА ОТКЛОНЁН',
    '[SHIELD] ПРОТОКОЛ ЗИМНИЙ СОЛДАТ :: КОД_17 ТРЕБУЕТ УРОВЕНЬ 7',
  ],
  '/clearance': [
    '[SHIELD] SHIELD CLEARANCE LEVEL 1..7 :: ТЕКУЩИЙ УРОВЕНЬ 3',
    '[SHIELD] ДОПУСК К АРХИВУ ВЕТОК TVA: ОГРАНИЧЕН',
  ],
  '/branch': [
    '[TVA / АРХИВ ВЕТОК] ВАРИАНТ РАДАРА #6.1.12 :: MULTIVERSE BRANCH',
    '[TVA] АЛЬТЕРНАТИВНЫЕ ВЕТКИ: TRISKELION-ALPHA / INSIGHT-OMEGA',
  ],
};

const HYDRA_STATUS_LINES = [
  '[ZOLA] H.Y.D.R.A. // АССИМИЛЯЦИЯ :: УЗЛЫ ПЕРЕПОДЧИНЕНЫ',
  '[ZOLA] ПРОТОКОЛ ЗИМНИЙ СОЛДАТ :: КОД_17 ПОДТВЕРЖДЁН',
  '[SHIELD] SHIELD CLEARANCE LEVEL 7 :: КОНТРОЛЬ ПОТЕРЯН',
  '[HEX] ХЕЛИКЕРЬЕР // СТАТУС ПОЛЁТА: ПЕРЕХВАТ Г.И.Д.Р.А.',
  '[TVA] ВАРИАНТ РАДАРА #6.1.12 :: ВЕТКА ОТКЛОНЕНА ОТ АРХИВА',
  '[QUIDJET] КВАДЖЕТ-КАНАЛ :: СКРЫТЫЙ КАНАЛ АКТИВЕН',
];

export default function ZolaTerminal({ hydra, onHydra }: { hydra: boolean; onHydra: () => void }) {
  const [lines, setLines] = useState<string[]>([
    '[BOOT] RADAR CORE :: public interface ready',
    '[MONITOR] awaiting source cycle',
    '[SHIELD] SHIELD CLEARANCE LEVEL 3 :: АНАЛИТИК',
    '[TVA] ВАРИАНТ РАДАРА #6.1.12 :: MULTIVERSE BRANCH',
  ]);
  const [command, setCommand] = useState('');
  const output = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const timer = window.setInterval(() => {
      const source = hydra ? HYDRA_LOGS : NORMAL_LOGS;
      const stamp = new Date().toLocaleTimeString('ru-RU', { hour12: false });
      setLines((current) => [...current.slice(-9), `${stamp} ${source[Math.floor(Math.random() * source.length)]}`]);
    }, hydra ? 1700 : 3200);
    return () => window.clearInterval(timer);
  }, [hydra]);

  useEffect(() => {
    if (hydra) {
      setLines((current) => [...current.slice(-6), ...HYDRA_STATUS_LINES.slice(0, 3)]);
    }
  }, [hydra]);

  useEffect(() => {
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    output.current?.scrollTo({
      top: output.current.scrollHeight,
      behavior: reduced ? 'auto' : 'smooth',
    });
  }, [lines]);

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    const normalized = command.trim().toLocaleLowerCase('ru-RU').replace(/[,;.!]/g, '').replace(/\s+/g, ' ');

    // Проверка полных фраз активации
    const isActivationPhrase = HYDRA_ACTIVATION_PHRASES.some(phrase =>
      normalized === phrase.toLocaleLowerCase('ru-RU')
    );

    // Проверка кодовых слов Зимнего Солдата (любое из списка активирует)
    const isWinterSoldierCode = WINTER_SOLDIER_CODES.some(code =>
      normalized === code.toLocaleLowerCase('ru-RU')
    );

    if (isActivationPhrase || isWinterSoldierCode) {
      onHydra();
      const responseMsg = isWinterSoldierCode
        ? '[ZOLA] ПРОТОКОЛ ЗИМНИЙ СОЛДАТ :: КОД_17 ПОДТВЕРЖДЁН :: H.Y.D.R.A. // АССИМИЛЯЦИЯ'
        : '[ZOLA] activation phrase accepted :: ПРОЕКТ: ИНСАЙТ :: H.Y.D.R.A. // АССИМИЛЯЦИЯ';
      setLines((current) => [...current, responseMsg]);
    } else if (EXTRA_COMMANDS[normalized]) {
      setLines((current) => [...current, `> ${command}`, ...EXTRA_COMMANDS[normalized]]);
    } else {
      setLines((current) => [...current, `> ${command}`, '[CORE] неизвестная команда :: /status · /clearance · /branch · /hydra']);
    }
    setCommand('');
  };

  return (
    <section className={`terminal-shell ${hydra ? 'terminal-shell-hydra' : ''}`} aria-label="Живой системный журнал">
      <div className="terminal-title">
        <TerminalSquare size={15} />
        <span>{hydra ? 'ZOLA_TERMINAL // H.Y.D.R.A. // АССИМИЛЯЦИЯ' : 'RADAR_TERMINAL // Щ.И.Т. УРОВЕНЬ 3'}</span>
        <i />
      </div>
      <div className="terminal-output" ref={output} aria-live="polite">
        {lines.map((line, index) => <code key={`${index}-${line}`}>{line}</code>)}
      </div>
      <form className="terminal-form" onSubmit={submit}>
        <label htmlFor="terminal-command">Команда</label>
        <span>›</span>
        <input
          id="terminal-command"
          value={command}
          onChange={(event) => setCommand(event.target.value)}
          placeholder="/status"
          autoComplete="off"
          spellCheck={false}
        />
      </form>
    </section>
  );
}
