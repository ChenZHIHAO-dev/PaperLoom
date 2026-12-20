import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import ts from "typescript";

// Exercise pure production helpers without a browser or synthetic runtime data.
async function load(file) {
  const source = readFileSync(new URL(file, import.meta.url), "utf8");
  const code = ts.transpileModule(source, {
    compilerOptions: {
      target: ts.ScriptTarget.ES2022,
      module: ts.ModuleKind.ES2022,
    },
  }).outputText;
  return import(
    "data:text/javascript;base64," + Buffer.from(code).toString("base64")
  );
}
const { readPlanningLocation, planningUrl } = await load(
  "./planningLocation.ts",
);
const {
  localEventTime,
  nextEvent,
  displayEdition,
  timelineScope,
  timelineStageEvent,
  sourceZone,
  dateOnlyNote,
  originalEventTime,
} = await load("./conferenceUtils.ts");
const { timelineMarks, dayValue } = await load("./timelineData.ts");
const { syncFinished, syncNoticeForStatus } = await load("./syncState.ts");

test("manual source sync distinguishes accepted, in-flight, cooldown and denied", () => {
  assert.equal(syncNoticeForStatus(202), "queued");
  assert.equal(syncNoticeForStatus(409), "running");
  assert.equal(syncNoticeForStatus(429), "cooldown");
  assert.equal(syncNoticeForStatus(403), "forbidden");
  assert.equal(syncNoticeForStatus(500), "failed");
});
test("same-attempt 409 polling ends after an observed running task finishes", () => {
  assert.equal(syncFinished("running", "same", "same", true), false);
  assert.equal(syncFinished("degraded", "same", "same", true), true);
  assert.equal(syncFinished("ok", "new", "old", false), true);
  assert.equal(syncFinished("ok", "old", "old", false), false);
});

test("share URL preserves application route and exact planning state", () => {
  const value = readPlanningLocation(
    "?ddl_view=systems&ddl_tags=arch,ai_infra&ddl_days=90&ddl_status=upcoming&ddl_sort=deadline&ddl_mode=timeline&ddl_tz=UTC&ddl_new=1&ddl_official=1&venue=isca&ddl_page=2",
  );
  const url = planningUrl("?view=deadlines&readerSource=cloud", value);
  const q = new URL(url, "https://example.com").searchParams;
  assert.equal(q.get("view"), "deadlines");
  assert.equal(q.get("readerSource"), "cloud");
  assert.equal(q.get("venue"), "isca");
  assert.deepEqual(readPlanningLocation(url.slice(1)), value);
});
test("malformed query values cannot become arbitrary API filters", () => {
  const value = readPlanningLocation(
    "?ddl_view=oops&ddl_rank=admin&ddl_days=-1&ddl_page=Infinity&ddl_tz=invalid&venue=../../private&ddl_tags=bad,arch",
  );
  assert.equal(value.view, "ccf");
  assert.equal(value.page, 1);
  assert.equal(value.filters.rank, "A,B");
  assert.equal(value.filters.days, 0);
  assert.equal(value.timezone, "local");
  assert.equal(value.venue, null);
  assert.equal(value.filters.tags, undefined);
});
test("time window is cleared outside Upcoming and tags match registered names", () => {
  const value = readPlanningLocation(
    "?ddl_view=systems&ddl_tags=arch,arch,untrusted,network&ddl_status=all&ddl_days=90",
  );
  assert.equal(value.filters.days, 0);
  assert.equal(value.filters.tags, "arch,network");
});
test("UTC, Beijing, AoE and daylight-saving PT convert only exact instants", () => {
  const precise = { precision: "minute", utc: "2027-07-01T12:00:00Z" };
  assert.match(localEventTime(precise, "en", "UTC"), /12:00/);
  assert.match(localEventTime(precise, "en", "Asia/Shanghai"), /20:00/);
  assert.match(localEventTime(precise, "en", "Etc/GMT+12"), /00:00/);
  assert.match(localEventTime(precise, "en", "America/Los_Angeles"), /05:00/);
  assert.match(
    localEventTime(
      { ...precise, utc: "2027-01-01T12:00:00Z" },
      "en",
      "America/Los_Angeles",
    ),
    /04:00/,
  );
  assert.equal(
    localEventTime({ ...precise, precision: "date" }, "en", "UTC"),
    "",
  );
  assert.equal(localEventTime({ ...precise, utc: "invalid" }, "en", "UTC"), "");
});
test("fresh submission track wins over an earlier registered-only deadline", () => {
  const now = Date.parse("2026-12-20T00:00:00Z");
  const event = (date, extra = {}) => ({
    type: "full",
    date,
    timezone: "UTC",
    precision: "date",
    ...extra,
  });
  const item = {
    id: "x",
    year: 2028,
    location: "Future city",
    events: [
      event("2026-12-21", {
        requires_existing_abstract: true,
        edition_year: 2028,
      }),
      event("2027-01-10", { edition_year: 2027 }),
    ],
    edition_summaries: [{ year: 2027, location: "Active city" }],
  };
  const before = JSON.stringify(item);
  assert.equal(nextEvent(item, now).date, "2027-01-10");
  assert.equal(displayEdition(item, now).location, "Active city");
  assert.equal(JSON.stringify(item), before);
});
test("timeline rejects impossible dates and keeps same-day tracks in separate hit lanes", () => {
  assert.equal(dayValue("2027-02-30"), undefined);
  const first = Date.UTC(2027, 0, 1),
    end = Date.UTC(2028, 0, 1);
  const marks = timelineMarks(
    {
      id: "x",
      year: 2027,
      events: [
        { type: "full", date: "2027-01-10", track: "a", edition_year: 2027 },
        { type: "full", date: "2027-01-10", track: "b", edition_year: 2027 },
        { type: "full", date: "2028-01-01" },
        { type: "full", date: "2027-02-30" },
      ],
    },
    first,
    end,
  );
  assert.equal(marks.length, 2);
  assert.notEqual(marks[0].lane, marks[1].lane);
  assert.deepEqual(
    marks.map((m) => m.event.track),
    ["a", "b"],
  );
});
test("meeting visual width retains exact inclusive days, clipping and start-only precision", () => {
  const first = Date.UTC(2027, 0, 1),
    end = Date.UTC(2028, 0, 1);
  const item = {
    id: "x",
    year: 2027,
    events: [],
    edition_summaries: [
      { year: 2027, start_date: "2027-06-01", end_date: "2027-06-03" },
      { year: 2028, start_date: "2027-12-30", end_date: "2028-01-03" },
      { year: 2027, start_date: "2027-08-01" },
    ],
  };
  const before = JSON.stringify(item);
  const marks = timelineMarks(item, first, end);
  assert.equal(marks.length, 3);
  assert.equal(marks[0].width, 3 / 365);
  assert.equal(marks[1].width, 0);
  assert.equal(marks[2].width, 2 / 365);
  assert.equal(marks[2].end, "2028-01-03");
  assert.equal(JSON.stringify(item), before);
});

test("account advice never replaces an abstract submission deadline", () => {
  const now = Date.parse("2026-12-20T00:00:00Z");
  const base = {
    precision: "date",
    timezone: "AoE",
    edition_year: 2027,
    track: "2027 · main",
  };
  const advice = { ...base, type: "account_creation", date: "2026-12-31" };
  const abstract = { ...base, type: "abstract", date: "2027-01-14" };
  assert.equal(
    nextEvent({ year: 2027, events: [advice, abstract] }, now),
    abstract,
  );
  assert.equal(nextEvent({ year: 2027, events: [advice] }, now), undefined);
});
test("mini stages isolate exact edition and track instead of mixing previous rounds", () => {
  const now = Date.parse("2026-12-20T00:00:00Z");
  const base = { precision: "date", timezone: "AoE", edition_year: 2027 };
  const item = {
    year: 2027,
    events: [
      { ...base, type: "full", date: "2026-12-23", track: "2027 · round2" },
      { ...base, type: "rebuttal", date: "2026-11-30", track: "2027 · round1" },
      {
        ...base,
        type: "notification",
        date: "2027-02-10",
        track: "2027 · round2",
      },
      {
        ...base,
        edition_year: 2026,
        type: "rebuttal",
        date: "2027-01-02",
        track: "2027 · round2",
      },
    ],
  };
  const scoped = timelineScope(item, now);
  assert.equal(scoped.track, "2027 · round2");
  assert.equal(scoped.events.length, 2);
  assert.equal(
    timelineStageEvent(scoped.events, ["rebuttal"], now, scoped.next),
    undefined,
  );
  assert.equal(
    timelineStageEvent(scoped.events, ["notification"], now, scoped.next).date,
    "2027-02-10",
  );
  // A contradictory same-track stage is retained in details but never drawn backwards.
  const inconsistent = [
    ...scoped.events,
    { ...base, type: "rebuttal", date: "2026-11-30", track: scoped.track },
  ];
  assert.equal(timelineStageEvent(inconsistent, ["rebuttal"], now), undefined);
});
test("source time labels normalize AoE without inventing a date-only clock", () => {
  for (const zone of ["AoE", "UTC-12", "UTC-12:00", "AoE (UTC-12:00)"])
    assert.equal(sourceZone(zone), "AoE (UTC-12)");
  const node = {
    date: "2027-01-14",
    precision: "date",
    timezone: "AoE",
    time: null,
  };
  assert.equal(originalEventTime(node, "zh"), "2027-01-14");
  assert.match(dateOnlyNote(node, "zh"), /未公布具体钟点/);
  assert.equal(localEventTime(node, "zh", "Asia/Shanghai"), "");
  assert.equal(
    originalEventTime(
      {
        ...node,
        precision: "minute",
        time: "23:59",
        utc: "2027-01-15T11:59:00Z",
      },
      "zh",
    ),
    "2027-01-14 23:59 AoE (UTC-12)",
  );
  assert.equal(
    localEventTime(
      { ...node, precision: "minute", utc: "2027-01-15T11:59:00Z" },
      "zh",
      "Asia/Shanghai",
    ),
    "北京时间 2027-01-15 19:59",
  );
});
