import {
  CholeskyDecomposition,
  Matrix,
  fitRobustBank,
  prepareReferenceRows
} from "./fpd-tzjpngqj.js";
import {
  countNumbers,
  hellingerFeature,
  orderedBlockFeature
} from "./fpd-556edn2s.js";
import {
  sha256,
  missing,
  atomicWrite
} from "./fpd-gdzsdrdm.js";
import {
  encodeDetector,
  POSITIONAL_WEIGHTS,
  positionalFeatures,
  rankSharedNumbers
} from "./fpd-7wqdxtc5.js";
import {
  parseReference
} from "./fpd-56hywvkv.js";



// offline/retrain.ts
import { readFile as readFile2 } from "node:fs/promises";
import { join } from "node:path";
import { randomUUID } from "node:crypto";

// offline/math.ts
var mean = (values) => values.reduce((sum, value) => sum + value, 0) / values.length;
var dot = (a, b) => a.reduce((sum, value, i) => sum + value * b[i], 0);
function fitTransform(blocks, weights) {
  const params = blocks[0].map((block, part) => {
    const center = block.map((_, j) => mean(blocks.map((row) => row[part][j])));
    const scale = center.map((value, j) => {
      const deviation = Math.sqrt(mean(blocks.map((row) => (row[part][j] - value) ** 2)));
      return deviation < 0.0000000001 ? 1 : deviation;
    });
    return { mean: center, scale };
  });
  const values = blocks.map((parts) => parts.flatMap((block, part) => {
    const scaled = block.map((value, j) => (value - params[part].mean[j]) / params[part].scale[j]);
    const length = Math.max(Math.sqrt(dot(scaled, scaled)), 0.000000000001);
    return scaled.map((value) => value / length * Math.sqrt(weights[part]));
  }));
  return { params, values };
}
function withinClassCovariance(values, labels, classes, shrinkage, equalClassCovariance) {
  const dimension = values[0].length;
  const centers = Array.from({ length: classes }, () => new Float64Array(dimension));
  const counts = Array(classes).fill(0);
  values.forEach((row, i) => {
    counts[labels[i]]++;
    for (let j = 0;j < dimension; j++)
      centers[labels[i]][j] += row[j];
  });
  centers.forEach((row, k) => {
    if (!counts[k])
      throw new Error("Every reference model needs training rows.");
    for (let j = 0;j < dimension; j++)
      row[j] /= counts[k];
  });
  const covariance = Array.from({ length: dimension }, () => new Float64Array(dimension));
  const residual = new Float64Array(dimension);
  for (let row = 0;row < values.length; row++) {
    const label = labels[row], center = centers[label];
    const weight = equalClassCovariance ? 1 / (classes * counts[label]) : 1 / values.length;
    for (let i = 0;i < dimension; i++)
      residual[i] = values[row][i] - center[i];
    for (let i = 0;i < dimension; i++) {
      const target = covariance[i], value = residual[i] * weight;
      for (let j = 0;j <= i; j++)
        target[j] += value * residual[j];
    }
  }
  const trace = covariance.reduce((sum, row, i) => sum + row[i], 0) / dimension;
  const target = equalClassCovariance ? trace : Math.max(trace, 0.000000000001);
  for (let i = 0;i < dimension; i++) {
    for (let j = 0;j <= i; j++) {
      const value = (1 - shrinkage) * covariance[i][j] + (i === j ? shrinkage * target : 0);
      covariance[i][j] = value;
      covariance[j][i] = value;
    }
  }
  return { centers, covariance };
}
function fitDiscriminant(values, labels, classes, shrinkage, equalClassCovariance) {
  const { centers, covariance } = withinClassCovariance(values, labels, classes, shrinkage, equalClassCovariance);
  const centerMatrix = new Matrix(centers.map((row) => Array.from(row)));
  const system = new CholeskyDecomposition(new Matrix(covariance.map((row) => Array.from(row))));
  const weights = system.solve(centerMatrix.transpose()).transpose().to2DArray();
  const bias = weights.map((row, k) => -0.5 * dot(row, Array.from(centers[k])) + (equalClassCovariance ? -Math.log(classes) : 0));
  if (!weights.every((row) => row.every(Number.isFinite)) || !bias.every(Number.isFinite)) {
    throw new Error("Discriminant fitting produced nonfinite parameters.");
  }
  return { weights, bias };
}
function softmax(scores, tau = 1) {
  const scaled = scores.map((value) => value * tau), maximum = Math.max(...scaled);
  const weights = scaled.map((value) => Math.exp(value - maximum));
  const total = weights.reduce((sum, value) => sum + value, 0);
  return weights.map((value) => value / total);
}
function fitTemperature(scores, truth) {
  let low = 0.001, high = 1000;
  for (let step = 0;step < 64; step++) {
    const tau = (low + high) / 2;
    const derivative = mean(scores.map((row, i) => dot(softmax(row, tau), row) - row[truth[i]]));
    if (!Number.isFinite(derivative))
      throw new Error("Temperature fitting produced a nonfinite derivative.");
    if (derivative > 0)
      high = tau;
    else
      low = tau;
  }
  return (low + high) / 2;
}

// offline/train.ts
function prepareTrainingRows(rows) {
  return rows.map((row) => {
    if (row.numbers.length < 80)
      throw new Error(`Reference sample ${row.row_id} has fewer than 80 valid numbers.`);
    const head = row.numbers.slice(0, 128);
    return {
      ...row,
      head: [hellingerFeature(countNumbers(head)), orderedBlockFeature(head)],
      positional: positionalFeatures(row.numbers)
    };
  });
}
function fitRanker(rows, ids) {
  const labels = rows.map((row) => ids.indexOf(row.source));
  if (labels.some((label) => label < 0))
    throw new Error("Training rows contain a model outside the bank.");
  const head = fitTransform(rows.map((row) => row.head), [0.75, 0.25]);
  const full = fitTransform(rows.map((row) => [row.h, row.o]), [0.75, 0.25]);
  const lda = fitDiscriminant(head.values, labels, ids.length, 0.05, true);
  const positional = fitTransform(rows.map((row) => row.positional), POSITIONAL_WEIGHTS);
  const positionHead = fitDiscriminant(positional.values, labels, ids.length, 0.5, false);
  return {
    head_params: head.params,
    full_params: full.params,
    lda_weights: lda.weights,
    lda_bias: lda.bias,
    references: ids.map((_, k) => full.values.filter((_, i) => labels[i] === k)),
    bank: fitRobustBank(rows, ids),
    blend: { frequency: 0.5, positional: 0.5 },
    positional: { params: positional.params, ...positionHead }
  };
}

// offline/reference.ts
var ENVIRONMENTS = Array.from({ length: 12 }, (_, i) => i + 1);
var environmentName = (environment) => `environment-${String(environment).padStart(2, "0")}`;
var baseCondition = (condition) => condition.split(":", 1)[0].split("-e", 1)[0].split("-p", 1)[0];
function referencePanel(rows, ids) {
  const first = new Map;
  for (const row of rows) {
    const key = JSON.stringify([row.source, row.challenge_id]);
    if (!first.has(key))
      first.set(key, row);
  }
  return ids.flatMap((model) => ENVIRONMENTS.map((environment) => {
    const condition = environmentName(environment);
    const members = Array.from({ length: 3 }, (_, i) => {
      const query = `query-${String(environment * 3 - 2 + i).padStart(2, "0")}`;
      const row = first.get(JSON.stringify([model, query]));
      if (!row)
        throw new Error(`Missing reference challenge: ${model}, ${query}.`);
      if (!new RegExp(`^${condition}(?:-[pe][0-9a-f]{12})?(?::.*)?$`).test(row.condition_id)) {
        throw new Error(`Reference condition mismatch: ${model}, ${condition}.`);
      }
      return row;
    });
    return {
      id: `${model}:${condition}`,
      model,
      environment,
      row_ids: members.map((row) => row.row_id),
      recorded_conditions: members.map((row) => row.condition_id),
      reasoning_efforts: members.map((row) => row.reasoning_effort)
    };
  }));
}

// offline/calibrate.ts
var topIndex = (values) => values.indexOf(Math.max(...values));
function binaryMetrics(probabilities, truth) {
  const correct = probabilities.map((row, i) => Number(topIndex(row) === truth[i]));
  const confidence = probabilities.map((row) => Math.max(...row));
  const accuracy = mean(correct), positives = correct.reduce((sum, value) => sum + value, 0);
  const ordered = confidence.map((value, i) => ({ value, correct: correct[i] })).sort((a, b) => a.value - b.value);
  let wins = 0, negatives = 0;
  for (let i = 0;i < ordered.length; ) {
    let end = i + 1;
    while (end < ordered.length && ordered[end].value === ordered[i].value)
      end++;
    let positive = 0;
    for (let j = i;j < end; j++)
      positive += ordered[j].correct;
    const negative = end - i - positive;
    wins += positive * (negatives + 0.5 * negative);
    negatives += negative;
    i = end;
  }
  let ece = 0;
  for (let bin = 0;bin < 10; bin++) {
    const indices = confidence.flatMap((value, i) => Math.min(9, Math.floor(value * 10)) === bin ? [i] : []);
    if (indices.length)
      ece += indices.length / truth.length * Math.abs(mean(indices.map((i) => confidence[i])) - mean(indices.map((i) => correct[i])));
  }
  return {
    groups: truth.length,
    top1_correct: positives,
    accuracy,
    binary_nll: -mean(confidence.map((value, i) => Math.log(Math.max(correct[i] ? value : 1 - value, 0.000000000000001)))),
    binary_brier: mean(confidence.map((value, i) => (value - correct[i]) ** 2)),
    auc: positives && negatives ? wins / (positives * negatives) : null,
    ece,
    constant_binary_nll: -mean(correct.map((value) => Math.log(Math.max(value ? accuracy : 1 - accuracy, 0.000000000000001)))),
    constant_binary_brier: accuracy * (1 - accuracy),
    multiclass_nll: -mean(probabilities.map((row, i) => Math.log(Math.max(row[truth[i]], 0.000000000000001))))
  };
}
function calibrate(run, rows, panel, artifact, progress) {
  const ids = artifact.model_ids, byId = new Map(rows.map((row) => [row.row_id, row]));
  const truth = panel.map((group) => ids.indexOf(group.model));
  const numbers = panel.map((group) => group.row_ids.map((id) => byId.get(id).numbers));
  const pairScores = new Map;
  const scores = Array(panel.length);
  let fits = 0;
  function scoreFold(excluded) {
    const conditions = new Set(excluded.map(environmentName));
    const training = rows.filter((row) => !conditions.has(baseCondition(row.condition_id)));
    const held = panel.flatMap((group, i) => excluded.includes(group.environment) ? [i] : []);
    const heldIds = new Set(held.flatMap((i) => panel[i].row_ids));
    if (training.some((row) => heldIds.has(row.row_id)) || new Set(training.map((row) => row.source)).size !== ids.length) {
      throw new Error("Held-out rows leaked into training or a model lost all training rows.");
    }
    const ranker = fitRanker(training, ids);
    const predictions = held.map((i) => rankSharedNumbers(numbers[i], { ...artifact, ranker }));
    if (predictions.some((row) => row.length !== ids.length || !row.every(Number.isFinite))) {
      throw new Error("Fold predictions are incomplete or nonfinite.");
    }
    const name = excluded.map((value) => String(value).padStart(2, "0")).join("-");
    progress(`FOLD ${name}: ${training.length} training rows (${++fits}/78)`);
    return new Map(held.map((index, i) => [index, predictions[i]]));
  }
  for (const environment of ENVIRONMENTS) {
    for (const [i, prediction] of scoreFold([environment]))
      scores[i] = prediction;
    for (let inner = environment + 1;inner <= 12; inner++) {
      pairScores.set(`${environment}-${inner}`, scoreFold([environment, inner]));
    }
  }
  const tau = fitTemperature(scores, truth), nestedTau = {};
  const nested = Array(panel.length);
  for (const environment of ENVIRONMENTS) {
    const inner = panel.flatMap((group, i) => group.environment !== environment ? [i] : []);
    const innerScores = inner.map((i) => {
      const other = panel[i].environment;
      return pairScores.get(`${Math.min(environment, other)}-${Math.max(environment, other)}`).get(i);
    });
    nestedTau[environment] = fitTemperature(innerScores, inner.map((i) => truth[i]));
    panel.forEach((group, i) => {
      if (group.environment === environment)
        nested[i] = softmax(scores[i], nestedTau[environment]);
    });
  }
  const pooled = scores.map((row) => softmax(row, tau));
  const metrics = {
    tau,
    nested_tau: nestedTau,
    raw: binaryMetrics(scores.map((row) => softmax(row)), truth),
    pooled: binaryMetrics(pooled, truth),
    nested: binaryMetrics(nested, truth),
    confusions: nested.flatMap((row, i) => topIndex(row) !== truth[i] ? [{ truth: ids[truth[i]], prediction: ids[topIndex(row)] }] : []).sort((a, b) => a.truth < b.truth ? -1 : a.truth > b.truth ? 1 : a.prediction < b.prediction ? -1 : a.prediction > b.prediction ? 1 : 0)
  };
  const gate = metrics.nested;
  const passed = gate.binary_nll < gate.constant_binary_nll && gate.auc !== null && gate.auc > 0.75;
  const head = {
    schema: "shared-confidence-v2",
    method: "ranking-temperature",
    tau,
    binding: { base_sha256: artifact.base_sha256, reference_sha256: artifact.source_reference_sha256, model_ids: ids },
    calibration_run: run,
    fit_groups: panel.length,
    fit_environments: ENVIRONMENTS.length,
    scope: "Closed-set reference calibration. No unknown-model probability, acceptance threshold or identity certificate."
  };
  progress(`METRICS ${JSON.stringify({ tau, nested: gate, raw: metrics.raw, confusions: metrics.confusions })}`);
  return { passed, head };
}

// offline/export.ts
import { readFile } from "node:fs/promises";
function serialize(value) {
  return JSON.stringify(value, (_, item) => {
    if (typeof item === "number" && !Number.isFinite(item))
      throw new Error("Training produced nonfinite data.");
    return item;
  }, 2) + `
`;
}
var fileHash = async (path) => sha256(await readFile(path));

// offline/retrain.ts
async function optionalHash(path) {
  return fileHash(path).catch((error) => {
    if (missing(error))
      return null;
    throw error;
  });
}
async function retrain(dataDir, progress = () => {}) {
  progress("VALIDATE reference data and bank");
  const referencePath = join(dataDir, "unified_reference.jsonl"), bankPath = join(dataDir, "unified_bank.json");
  const referenceBytes = await readFile2(referencePath), bankBytes = await readFile2(bankPath);
  const referenceSha = sha256(referenceBytes), bankSha = sha256(bankBytes);
  const bank = JSON.parse(bankBytes.toString());
  if (bank.schema !== "robust-number-fingerprint-bank" || bank.reference_sha256 !== referenceSha) {
    throw new Error("Reference data and bank differ; rebuild the bank first.");
  }
  const ids = bank.models.map((model) => model.id);
  if (ids.length < 2 || new Set(ids).size !== ids.length)
    throw new Error("Ranking needs at least two distinct models.");
  const rows = prepareReferenceRows(parseReference(referenceBytes.toString()));
  if (new Set(rows.map((row) => row.source)).size !== ids.length || rows.some((row) => !ids.includes(row.source)) || bank.models.some((model) => rows.filter((row) => row.source === model.id).length !== model.response_count) || bank.robust.training_rows !== rows.length || JSON.stringify(bank.robust.model_order) !== JSON.stringify(ids)) {
    throw new Error("Reference rows and bank statistics differ; rebuild the bank first.");
  }
  const panel = referencePanel(rows, ids), training = prepareTrainingRows(rows);
  const detectorPath = join(dataDir, "shared_detector.bin"), previousSha = await optionalHash(detectorPath);
  const run = `${new Date().toISOString().replace(/[-:.]/g, "")}-${randomUUID().slice(0, 8)}`;
  progress(`TRAIN ${run}`);
  const ranker = fitRanker(training, ids);
  const artifact = {
    schema: "shared-detector-v2",
    source_run: run,
    base_sha256: sha256(serialize(ranker)),
    source_reference_sha256: referenceSha,
    bank_built_at: bank.built_at,
    bank_robust_sha256: sha256(serialize(bank.robust)),
    model_ids: ids,
    response_counts: bank.models.map((model) => model.response_count),
    ranker,
    calibration: null,
    calibration_sha256: null,
    probability_status: "unavailable"
  };
  progress("CALIBRATE 78 held-out ranker fits");
  const calibration = calibrate(run, training, panel, artifact, progress);
  if (!calibration.passed)
    throw new Error("Nested calibration rejected the detector; the METRICS line above has the gate values.");
  progress("EXPORT detector after calibration passed");
  artifact.calibration = calibration.head;
  artifact.calibration_sha256 = sha256(serialize(calibration.head));
  artifact.probability_status = "reference_calibrated";
  const payload = encodeDetector(artifact);
  if (await fileHash(referencePath) !== referenceSha || await fileHash(bankPath) !== bankSha || await optionalHash(detectorPath) !== previousSha) {
    throw new Error("Reference inputs or the installed detector changed during fitting.");
  }
  await atomicWrite(detectorPath, payload);
  return { path: detectorPath, bytes: payload.length, sha256: sha256(payload), models: ids.length };
}


export {retrain};
