import { useState } from 'react';
import { useTranslation } from '../i18n/useTranslation';

export const LEXARA_REPO = 'https://github.com/MakhmudSD/Lexara';
const SAMPLE_FILE = 'travel-policy.txt';
const SECTION = '§ 2';
const scenarios = ['answer', 'missing', 'interrupted'];

export function ReviewerDemoPreview() {
  const { t } = useTranslation();
  return <>
    <div className="landing-hero-demo-urlbar">{t('reviewer_demo_title')}</div>
    <div className="landing-hero-demo-msg landing-hero-demo-msg--user">{t('reviewer_demo_answer_question')}</div>
    <div className="landing-hero-demo-msg landing-hero-demo-msg--assistant">{t('reviewer_demo_answer_result')}</div>
    <div className="landing-hero-demo-footer">{SAMPLE_FILE} · {SECTION} · {t('reviewer_demo_replay')}</div>
  </>;
}

export default function ReviewerDemo() {
  const { t } = useTranslation();
  const [scenario, setScenario] = useState('answer');
  const hasEvidence = scenario === 'answer';

  return (
    <section id="reviewer-demo" className="landing-demo" aria-labelledby="reviewer-demo-title">
      <div className="landing-demo-window">
        <div className="reviewer-demo-heading">
          <h2 id="reviewer-demo-title">{t('reviewer_demo_title')}</h2>
          <p>{t('reviewer_demo_note')}</p>
        </div>
        <div className="landing-demo-body">
          <fieldset className="reviewer-demo-scenarios">
            <legend>{t('reviewer_demo_choose')}</legend>
            <div className="reviewer-demo-options">
              {scenarios.map(option => (
                <button key={option} type="button" aria-pressed={scenario === option} onClick={() => setScenario(option)}>
                  {t(`reviewer_demo_${option}_label`)}
                </button>
              ))}
            </div>
          </fieldset>
          <div className="landing-demo-user">{t(scenario === 'missing' ? 'reviewer_demo_missing_question' : 'reviewer_demo_answer_question')}</div>
          <div className="landing-demo-assistant reviewer-demo-result">
            <p role="status">{t(`reviewer_demo_${scenario}_result`)}</p>
            {hasEvidence && (
              <details className="reviewer-demo-evidence">
                <summary>{t('reviewer_demo_open')} · {SAMPLE_FILE} · {SECTION}</summary>
                <blockquote>{t('reviewer_demo_passage')}</blockquote>
              </details>
            )}
            {scenario === 'interrupted' && (
              <button type="button" className="reviewer-demo-retry" onClick={() => setScenario('answer')}>
                {t('reviewer_demo_retry')}
              </button>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
