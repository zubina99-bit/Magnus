import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { describe, expect, it } from 'vitest';

type Quad = number[][];
type Pose = { shiftEnd: number; studyStart: number; studyEnd: number; overlap: boolean; zoom: number; lift: number; caption: number };
type Scene = {
  COVER: Quad; SHEET: { width: number; height: number };
  pose: (p: number) => Pose;
  homography: (w: number, h: number, q: Quad) => number[];
  project: (m: number[], x: number, y: number) => number[];
  camera: (w: number, h: number, fx: number, fy: number, z: number) => { scale: number; x: number; y: number };
};
const context: { WorkStudyScene?: Scene } = {};
runInNewContext(readFileSync('planner/static/sample-scene.js', 'utf8'), context);
const scene = context.WorkStudyScene;
if (!scene) throw new Error('Sample scene helper did not load');

describe('Desk-to-week scroll scene', () => {
  it('opens on the photograph at scale 1.00 with the meeting ending at 6 and study at 6–7', () => {
    expect(scene.pose(0)).toMatchObject({ zoom: 1, lift: 0, shiftEnd: 6, studyStart: 6, studyEnd: 7 });
  });
  it('pushes the camera to 1.04 by a quarter of the scroll', () => {
    expect(scene.pose(.25).zoom).toBeCloseTo(1.04);
  });
  it('shows the extended meeting overlapping the original study hour before it moves', () => {
    expect(scene.pose(.83)).toMatchObject({ shiftEnd: 7, studyStart: 6, overlap: true });
  });
  it('ends with the meeting at 7 and exactly one study hour at 7–8', () => {
    expect(scene.pose(1)).toMatchObject({ shiftEnd: 7, studyStart: 7, studyEnd: 8, overlap: false, caption: 1 });
  });
  it('reverses deterministically', () => {
    scene.pose(1);
    expect(scene.pose(0)).toMatchObject({ shiftEnd: 6, studyStart: 6, lift: 0, caption: 0 });
  });
  it('maps the calendar sheet corners exactly onto the notebook cover', () => {
    const { width, height } = scene.SHEET;
    const m = scene.homography(width, height, scene.COVER);
    [[0, 0], [width, 0], [width, height], [0, height]].forEach(([x, y], i) => {
      const [px, py] = scene.project(m, x ?? 0, y ?? 0);
      expect(px).toBeCloseTo(scene.COVER[i]?.[0] ?? NaN, 6);
      expect(py).toBeCloseTo(scene.COVER[i]?.[1] ?? NaN, 6);
    });
  });
  it('crops the photograph to cover the viewport', () => {
    const cam = scene.camera(1366, 768, .4, .56, 1);
    expect(cam.scale * 1536).toBeGreaterThanOrEqual(1366);
    expect(cam.scale * 1024).toBeGreaterThanOrEqual(768);
  });
});
