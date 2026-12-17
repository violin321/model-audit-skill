import {readFileSync, writeFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {taskPrompt, extractAnswer, buildSheet, gradeSheet, buildHaystack, gradeLongOutput, LONG_PROMPT, scoreIq} from './vendor/cc/src/iq.js';
import {scoreRun, findIdentity} from './vendor/cc/src/verify.js';
import {scan} from './vendor/cc/src/stats.js';
import {generateChallenges, score, decodeDetector} from './vendor/sdk/core.mjs';
import {tokenizerPosterior, tokenizerVerdict, probingDone, nextProbes} from './vendor/lmfpd/tokenizer.mjs';
import suite from './vendor/lmfpd/suite.mjs';

const data = name => readFileSync(new URL('./vendor/' + name, import.meta.url));
const input = JSON.parse(readFileSync(0, 'utf8'));
const {seed, level, model} = input;
const dataset = JSON.parse(data('cc/src/dataset.json'));

function identity() {
  const probes = ['self_declare', 'knowledge', 'capability', 'behavior'];
  if (level === 'quick') {
    for (const key of probes) dataset[key] = dataset[key].filter(q => q.quick);
  }
  const questions = probes.flatMap(key => dataset[key]);
  if (!input.answers) {
    return questions.map(q => ({id:q.id, prompt:q['prompt_' + input.lang]}));
  }
  const answers = input.answers;
  const claimed = Object.fromEntries(dataset.self_declare.map(q => [q.id, answers[q.id]]));
  const v = scoreRun({claimed, answers, api:{model}}, dataset);
  return {
    version: dataset.version, confidence:v.confidence, level:v.level, cutoff:v.cutoff,
    claimed: v.identity?.label ?? null, requested:v.requestedIdentity?.label ?? null,
    capRatio:v.capRatio, fabrications:v.fabrications.length,
    missed:[...v.knowledge, ...v.capability].filter(q=>!q.pass).map(q=>q.id),
    deductions:v.deductions.map(d=>d.zh),
    signature: v.ascii ? createHash('sha256').update(v.ascii).digest('hex') : null
  };
}

function grade() {
  const report = gradeSheet(input.text, seed, level, model);
  const results = report.rounds[0].results;
  if (!results.every(r=>r.answer)) throw Error('incomplete');
  const verdict = scoreIq(report);
  return {
    correct: results.filter(r=>r.pass).length, total: results.length,
    tasks: report.tasks.map(t=>[t.kind,t.level]), ids: results.map(r=>r.id),
    generator: report.generator, version: report.iq_version,
    missed: results.flatMap((r,i)=>r.pass ? [] : [i+1]),
    score: verdict.score, byLevel: [verdict.l1,verdict.l2,verdict.l3]
  };
}

function fingerprint() {
  const read = name => input.local ? readFileSync(name) : data('data/' + name);
  const bank = JSON.parse(read('unified_bank.json'));
  const detector = decodeDetector(read('shared_detector.bin'));
  const outputs = input.samples.map(({values,expected})=>({text:values.join(', '),expected_count:expected}));
  const result = score(outputs,bank,detector,input.strict);
  return {...result,builtAt:bank.built_at};
}

function tokenizer() {
  const bank = JSON.parse(data('lmfpd/tokenizer_bank.json'));
  const {observations, maximum} = input;
  const asked = new Set(observations.map(o=>o.probe).filter(Boolean));
  const posterior = observations.length ? tokenizerPosterior(bank, observations) : null;
  if (input.finish) return {posterior,verdict:tokenizerVerdict(bank,posterior,model)};
  let probe = null, text = '';
  if (posterior && !probingDone(posterior,maximum)) {
    [probe] = nextProbes(bank, posterior, asked, 1);
    text = bank.probes.find(p=>p.id===probe).text;
  }
  return {probe, prompt:bank.wrapper.prefix + text + bank.wrapper.suffix};
}

async function train() {
  const {buildBank} = await import('./vendor/lmfpd/fpd-tzjpngqj.js');
  const {parseReference} = await import('./vendor/lmfpd/fpd-56hywvkv.js');
  const {retrain} = await import('./vendor/lmfpd/train.mjs');
  const reference = input.batches.map(r=>JSON.stringify(r)).join('\n') + '\n';
  const batches = parseReference(reference);
  const bank = buildBank(batches);
  bank.reference_sha256 = createHash('sha256').update(reference).digest('hex');
  writeFileSync('unified_reference.jsonl',reference);
  writeFileSync('unified_bank.json',JSON.stringify(bank));
  let metrics;
  try {
    const result = await retrain('.', message=>{
      if (message.startsWith('METRICS ')) metrics = JSON.parse(message.slice(8));
    });
    return {models:result.models, sha256:result.sha256, metrics};
  } catch (error) {
    if (error.message.includes('Nested calibration rejected')) return {rejected:true,metrics};
    throw error;
  }
}

async function main() {
  switch(input.op) {
    case 'generate': return generateChallenges(input.count);
    case 'score': return fingerprint();
    case 'sheet': {
      const sheet = buildSheet(seed,level,input.lang);
      return {prompt:sheet.text,count:sheet.tasks.length,hard:sheet.tasks.flatMap((t,i)=>t.level===3?[i+1]:[])};
    }
    case 'items': return buildSheet(seed,level,input.lang).tasks.map(t=>({id:t.id,prompt:taskPrompt(t,input.lang)}));
    case 'individual': {
      input.text = input.texts.map((answer,i)=>(i+1)+': '+(extractAnswer(answer)||'unknown')).join('\n');
      return grade();
    }
    case 'grade': return grade();
    case 'context': return buildHaystack(seed,input.tokens);
    case 'long': return input.text === undefined ? LONG_PROMPT : gradeLongOutput(input.text);
    case 'identity': return identity();
    case 'aliases': return model ? findIdentity(model,dataset) ?? {} : dataset.identities;
    case 'scan': return scan(input.anchor,input.checks);
    case 'tokenizer': return tokenizer();
    case 'suite': return suite;
    case 'train': return train();
    default: throw Error('unknown');
  }
}
console.log(JSON.stringify(await main()));
