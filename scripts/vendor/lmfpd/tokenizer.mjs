// shared/tokenizer-posterior.ts
var TOKENIZER_MODEL = {
  prior: { known: 0.8, relative: 0.1, alien: 0.1 },
  knownRates: [[0.02, 0.4], [0.06, 0.4], [0.15, 0.2]],
  relativeRates: [[0.2, 0.3], [0.4, 0.4], [0.7, 0.3]],
  narrow: 0.02,
  wide: 0.85,
  floor: 0.000001,
  offsetWindow: 3,
  alienSpread: 0.15,
  minimumProbes: 4,
  maximumProbes: 20,
  stopAt: 0.99,
  minimumGain: 0.0001,
  planned: 24
};
var logSumExp = (values) => {
  const top = Math.max(...values);
  return top === -Infinity ? top : top + Math.log(values.reduce((sum, value) => sum + Math.exp(value - top), 0));
};
var logGeometric = (distance, p) => Math.log((1 - p) / (1 + p)) + Math.abs(distance) * Math.log(p);
var logResidual = (distance, rate) => logSumExp([
  Math.log(1 - rate) + logGeometric(distance, TOKENIZER_MODEL.narrow),
  Math.log(rate) + logGeometric(distance, TOKENIZER_MODEL.wide),
  Math.log(TOKENIZER_MODEL.floor)
]);
var nearest = (delta, allowed) => allowed.reduce((best, value) => Math.abs(delta - value) < Math.abs(best) ? delta - value : best, Infinity);
var prepared = new WeakMap;
function prepare(bank) {
  let cached = prepared.get(bank);
  if (!cached) {
    const index = new Map(bank.probes.map((probe, j) => [probe.id, j]));
    const values = bank.classes.map((item) => item.counts.map((value, j) => item.alternatives?.[j] ?? [value]));
    const alienScale = bank.probes.map((_, j) => {
      const sorted = bank.classes.map((item) => item.counts[j]).sort((a, b) => a - b);
      return Math.exp(-1 / Math.max(1.5, TOKENIZER_MODEL.alienSpread * sorted[Math.floor(sorted.length / 2)]));
    });
    cached = { index, values, alienScale };
    prepared.set(bank, cached);
  }
  return cached;
}
function data(bank, observations) {
  const { index } = prepare(bank);
  return observations.map((observation) => {
    if (observation.probe === null)
      return { j: -1, tokens: observation.tokens };
    const j = index.get(observation.probe);
    if (j === undefined)
      throw new Error(`Probe text ${observation.probe} is not in the tokenizer bank.`);
    return { j, tokens: observation.tokens };
  });
}
var offsets = (baseline) => Array.from({ length: 2 * TOKENIZER_MODEL.offsetWindow + 1 }, (_, i) => baseline - TOKENIZER_MODEL.offsetWindow + i);
var allowedOf = (prepared, c, j) => j === -1 ? [0] : prepared.values[c][j];
var BASELINE_RATE = TOKENIZER_MODEL.knownRates[0][0];
function classEvidence(prepared, rows, c, grid, baseline) {
  const terms = [];
  let best = { log: -Infinity, offset: baseline };
  const prior = -Math.log(2 * TOKENIZER_MODEL.offsetWindow + 1);
  for (const offset of offsets(baseline)) {
    const residuals = rows.map((row) => nearest(row.tokens - offset, allowedOf(prepared, c, row.j)));
    for (const [rate, weight] of grid) {
      const log = residuals.reduce((sum, value, i) => sum + logResidual(value, rows[i].j === -1 ? BASELINE_RATE : rate), 0);
      terms.push(prior + Math.log(weight) + log);
      if (log > best.log)
        best = { log, offset };
    }
  }
  return { log: logSumExp(terms), offset: best.offset };
}
function alienEvidence(prepared, rows, size, baseline) {
  const prior = -Math.log(2 * TOKENIZER_MODEL.offsetWindow + 1);
  return logSumExp(offsets(baseline).map((offset) => prior + rows.reduce((sum, row) => {
    if (row.j === -1)
      return sum + logResidual(row.tokens - offset, BASELINE_RATE);
    const density = prepared.values.reduce((total, _, c) => total + Math.exp(logGeometric(nearest(row.tokens - offset, prepared.values[c][row.j]), prepared.alienScale[row.j])), 0) / size;
    return sum + Math.log(density + TOKENIZER_MODEL.floor);
  }, 0)));
}
function tokenizerPosterior(bank, observations) {
  const rows = data(bank, observations);
  const first = rows.find((row) => row.j === -1);
  if (!first)
    return null;
  const state = prepare(bank), size = bank.classes.length, prior = TOKENIZER_MODEL.prior;
  const known = bank.classes.map((_, c) => classEvidence(state, rows, c, TOKENIZER_MODEL.knownRates, first.tokens));
  const relative = bank.classes.map((_, c) => classEvidence(state, rows, c, TOKENIZER_MODEL.relativeRates, first.tokens));
  const logs = {
    known: known.map((item) => Math.log(prior.known / size) + item.log),
    relative: relative.map((item) => Math.log(prior.relative / size) + item.log),
    alien: Math.log(prior.alien) + alienEvidence(state, rows, size, first.tokens)
  };
  const evidence = logSumExp([...logs.known, ...logs.relative, logs.alien]);
  const probes = rows.filter((row) => row.j !== -1);
  const classes = bank.classes.map((item, c) => ({
    id: item.id,
    exact: Math.exp(logs.known[c] - evidence),
    related: Math.exp(logs.relative[c] - evidence),
    matched: probes.filter((row) => nearest(row.tokens - known[c].offset, state.values[c][row.j]) === 0).length,
    compared: probes.length,
    overhead: known[c].offset
  })).sort((a, b) => b.exact + b.related - a.exact - a.related);
  const labs = new Map;
  for (const [c, item] of bank.classes.entries()) {
    const lab = labs.get(item.lab) ?? { lab: item.lab, lab_name: item.lab_name, total: 0 };
    lab.total += Math.exp(logs.known[c] - evidence) + Math.exp(logs.relative[c] - evidence);
    labs.set(item.lab, lab);
  }
  const alien = Math.exp(logs.alien - evidence);
  return {
    classes,
    alien,
    answered: probes.length,
    unknown: alien + classes.reduce((sum, score) => sum + score.related, 0),
    labs: [...labs.values()].sort((a, b) => b.total - a.total)
  };
}
var PLAN_RATE = { known: 0.06, relative: 0.4 };
var PLAN_WINDOW = 24;
var densityTables = new Map;
function densityOf(distance, rate) {
  let table = densityTables.get(rate);
  if (!table) {
    table = Float64Array.from({ length: 2048 }, (_, d) => Math.exp(logResidual(d, rate)));
    densityTables.set(rate, table);
  }
  return table[Math.min(Math.abs(distance), 2047)];
}
var plans = new WeakMap;
function rootsOf(bank, state, atom, j) {
  let tables = plans.get(bank);
  if (!tables) {
    tables = bank.probes.map((_, p) => {
      const values = state.values.map((item) => item[p][0]);
      const low = Math.min(...values) - PLAN_WINDOW;
      return { low, size: Math.max(...values) + PLAN_WINDOW - low + 1, roots: new Map };
    });
    plans.set(bank, tables);
  }
  const plan = tables[j], key = `${atom.kind}:${atom.c}`;
  let roots = plan.roots.get(key);
  if (!roots) {
    const raw = Float64Array.from({ length: plan.size }, (_, i) => {
      const y = plan.low + i;
      if (atom.kind !== "alien")
        return densityOf(y - state.values[atom.c][j][0], PLAN_RATE[atom.kind]);
      return state.values.reduce((sum, item) => sum + Math.exp(logGeometric(y - item[j][0], state.alienScale[j])), 0);
    });
    const norm = raw.reduce((sum, value) => sum + value, 0);
    roots = raw.map((value) => Math.sqrt(value / norm));
    plan.roots.set(key, roots);
  }
  return roots;
}
var dot = (a, b) => {
  let sum = 0;
  for (let i = 0;i < a.length; i++)
    sum += a[i] * b[i];
  return sum;
};
var initialPlans = new WeakMap;
function nextProbes(bank, posterior, asked, count) {
  const initial = !posterior && asked.size === 0 ? initialPlans.get(bank)?.get(count) : undefined;
  if (initial)
    return [...initial];
  const state = prepare(bank);
  const position = new Map(bank.classes.map((item, c) => [item.id, c]));
  const scores = posterior?.classes.slice(0, TOKENIZER_MODEL.planned) ?? bank.classes.map((item) => ({ id: item.id, exact: 1, related: 0 }));
  const atoms = [];
  for (const score of scores) {
    const c = position.get(score.id);
    atoms.push({ group: score.id, weight: score.exact, kind: "known", c });
    if (score.related > 0)
      atoms.push({ group: "unknown", weight: score.related, kind: "relative", c });
  }
  if (posterior && posterior.alien > 0)
    atoms.push({ group: "unknown", weight: posterior.alien, kind: "alien", c: -1 });
  const total = atoms.reduce((sum, atom) => sum + atom.weight, 0) || 1;
  const pairs = [];
  for (let a = 0;a < atoms.length; a++) {
    for (let b = a + 1;b < atoms.length; b++) {
      if (atoms[a].group !== atoms[b].group)
        pairs.push({ a, b, weight: Math.sqrt(atoms[a].weight * atoms[b].weight) / total });
    }
  }
  const candidates = bank.probes.map((probe, j) => ({ id: probe.id, j })).filter((candidate) => !asked.has(candidate.id));
  const coefficients = new Map(candidates.map(({ id, j }) => {
    const roots = atoms.map((atom) => rootsOf(bank, state, atom, j));
    return [id, pairs.map(({ a, b }) => dot(roots[a], roots[b]))];
  }));
  const remaining = pairs.map(() => 1);
  const chosen = [];
  while (chosen.length < count) {
    let best;
    for (const { id } of candidates) {
      if (chosen.includes(id))
        continue;
      const bc = coefficients.get(id);
      const gain = pairs.reduce((sum, pair, t) => sum + pair.weight * remaining[t] * (1 - bc[t]), 0);
      if (!best || gain > best.gain)
        best = { id, gain };
    }
    if (!best || best.gain < TOKENIZER_MODEL.minimumGain)
      break;
    chosen.push(best.id);
    const bc = coefficients.get(best.id);
    bc.forEach((value, t) => {
      remaining[t] *= value;
    });
  }
  if (!posterior && asked.size === 0) {
    const cache = initialPlans.get(bank) ?? new Map;
    cache.set(count, [...chosen]);
    initialPlans.set(bank, cache);
  }
  return chosen;
}
var normalizeModel = (model) => model.trim().toLowerCase().replace(/^.*\//, "").replace(/:.*$/, "");
function expectedClasses(bank, model) {
  const id = normalizeModel(model);
  if (!id)
    return null;
  const vendor = bank.api_models.find((entry) => new RegExp(entry.pattern, "i").test(id));
  if (vendor)
    return { expected: vendor.class ? [vendor.class] : [], vendor: vendor.vendor, firstParty: true };
  const classes = bank.classes.filter((item) => item.aliases.some((alias) => new RegExp(alias, "i").test(id)));
  return classes.length ? { expected: classes.map((item) => item.id), vendor: classes[0].lab_name, firstParty: false } : null;
}
var classPosterior = (posterior, classes, relatives) => posterior.classes.filter((score) => classes.includes(score.id)).reduce((sum, score) => sum + score.exact + (relatives ? score.related : 0), 0);
function tokenizerVerdict(bank, posterior, model = "") {
  const byExact = posterior.classes.reduce((best, score) => score.exact > best.exact ? score : best);
  const byRelated = posterior.classes.reduce((best, score) => score.related > best.related ? score : best);
  const [kind, top, confidence] = byExact.exact >= posterior.unknown ? ["exact", byExact, byExact.exact] : byRelated.related >= posterior.alien ? ["related", byRelated, byRelated.related] : ["unknown", posterior.classes[0], posterior.unknown];
  const expected = model ? expectedClasses(bank, model) : null;
  let claim = null;
  if (expected) {
    const probability = expected.expected.length ? classPosterior(posterior, expected.expected, !expected.firstParty) : posterior.unknown;
    claim = { ...expected, probability, status: probability >= 0.9 ? "consistent" : probability <= 0.1 ? "inconsistent" : "uncertain" };
  }
  return { kind, top, confidence, claim };
}
function probingDone(posterior, maximum = TOKENIZER_MODEL.maximumProbes) {
  if (posterior.answered >= maximum)
    return true;
  if (posterior.answered < TOKENIZER_MODEL.minimumProbes)
    return false;
  const top = posterior.classes[0];
  return Math.max(top.exact, posterior.unknown) >= TOKENIZER_MODEL.stopAt;
}


export {tokenizerPosterior,tokenizerVerdict,nextProbes,probingDone};
