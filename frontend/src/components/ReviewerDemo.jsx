import { useState } from 'react';
import { useTranslation } from '../i18n/useTranslation';
import recording from '../data/reviewer-retrieval.json';

export const LEXARA_REPO = 'https://github.com/MakhmudSD/Lexara';
const answerCase = recording.cases.find(item => item.id === 'reviewer-answer');
const missingCase = recording.cases.find(item => item.id === 'reviewer-missing');
const conflictCase = recording.cases.find(item => item.id === 'reviewer-conflict');
const evidence = answerCase.ranked.find(item => answerCase.requiredPassageIds.includes(item.id));
const scenarios = ['answer', 'conflict', 'missing', 'interrupted'];

function SourceLabel({ source }) {
  const { t } = useTranslation();
  return <>
    <span lang="en">#{source.rank} · {source.file} · {source.section}</span>
    {source.documentDate && <> · {t('reviewer_recording_document_date')} <time dateTime={source.documentDate}>{source.documentDate}</time></>}
  </>;
}

function RecordedPassage({ source }) {
  const { t } = useTranslation();
  return <details className="reviewer-demo-evidence">
    <summary>{t('reviewer_demo_open')} · <SourceLabel source={source} /></summary>
    {source.documentHeader && <p className="reviewer-demo-ranking-note" lang="en">{source.documentHeader}</p>}
    <blockquote lang="en">{source.passage}</blockquote>
  </details>;
}

export function ReviewerDemoPreview() {
  const { t } = useTranslation();
  return <>
    <div className="landing-hero-demo-urlbar">{t('reviewer_recording_badge')}</div>
    <div className="landing-hero-demo-msg landing-hero-demo-msg--user" lang="en">{answerCase.question}</div>
    <div className="landing-hero-demo-msg landing-hero-demo-msg--assistant">{t('reviewer_demo_answer_result')}</div>
    <div className="landing-hero-demo-footer">{evidence && <SourceLabel source={evidence} />}</div>
  </>;
}

export default function ReviewerDemo() {
  const { t } = useTranslation();
  const [scenario, setScenario] = useState('answer');
  const activeCase = scenario === 'missing' ? missingCase : scenario === 'conflict' ? conflictCase : answerCase;
  const conflictEvidence = scenario === 'conflict'
    ? activeCase.ranked.filter(source => activeCase.requiredPassageIds.includes(source.id)) : [];
  const conflictIncomplete = scenario === 'conflict' && conflictEvidence.length < activeCase.requiredPassageIds.length;
  const resultLabel = conflictIncomplete ? 'reviewer_recording_conflict_partial' : `reviewer_demo_${scenario}_result`;

  return (
    <section id="reviewer-demo" className="landing-demo" aria-labelledby="reviewer-demo-title">
      <div className="landing-demo-window">
        <div className="reviewer-demo-heading">
          <h2 id="reviewer-demo-title">{t('reviewer_demo_title')}</h2>
          <p>{t('reviewer_recording_note')}</p>
          <a className="reviewer-demo-method" href={`${LEXARA_REPO}/blob/main/docs/reviewer-retrieval.md`}>
            {t('reviewer_recording_method')}
          </a>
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
          <div className="landing-demo-user" lang="en">{activeCase.question}</div>
          <div className="landing-demo-assistant reviewer-demo-result" data-scenario={scenario}>
            {scenario === 'missing' && <strong className="reviewer-demo-result-label">{t('reviewer_recording_no_evidence')}</strong>}
            {scenario === 'conflict' && <strong className="reviewer-demo-result-label">{t('reviewer_demo_conflict_label')}</strong>}
            <p role="status">{t(resultLabel)}</p>
            {scenario === 'answer' && evidence && <RecordedPassage source={evidence} />}
            {conflictEvidence.map(source => <RecordedPassage key={source.id} source={source} />)}
            {scenario === 'interrupted' ? (
              <button type="button" className="reviewer-demo-retry" onClick={() => setScenario('answer')}>
                {t('reviewer_demo_retry')}
              </button>
            ) : (
              <details key={scenario} className="reviewer-demo-ranking">
                <summary>{t('reviewer_recording_rankings')}</summary>
                <ol>
                  {activeCase.ranked.map(source => (
                    <li key={source.id}><details>
                      <summary><SourceLabel source={source} /></summary>
                      <p lang="en">{source.passage}</p>
                    </details></li>
                  ))}
                </ol>
                <p className="reviewer-demo-ranking-note">{t('reviewer_recording_limits')}</p>
              </details>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
