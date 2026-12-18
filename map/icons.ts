// Stroke icons share the same 24 px grid in the controls and on the canvas.
export const shapes = {
  settings:
    'M3 6h8m4 0h6M3 12h3m4 0h11M3 18h11m4 0h3 M15 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0 M10 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0 M18 18a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  copy: 'M8 8h12v13H8ZM4 16H3V3h12v1',

  folder: 'M3 19V5h7l2 3h9v11Z',
  plus: 'M5 12h14M12 5v14',
  minus: 'M5 12h14',
  close: 'M6 6l12 12M18 6 6 18',
  next: 'm9 6 6 6-6 6',
  back: 'm10 5-7 7 7 7M3 12h18',
  arrow: 'M3 12h18m-7-7 7 7-7 7',
  check: 'm4 12 5 5L20 6',
  history: 'M3 5v5h5M3 10a9 9 0 1 1 2 8M12 7v5l3 2',
  undo: 'M9 4 3 10l6 6M3 10h12a6 6 0 0 1 0 12',
  refresh: 'M20 11a8 8 0 1 0-2 7M20 4v7h-7',
  fit: 'M3 9V4h5m8 0h5v5M3 15v5h5m8 0h5v-5',
  map: 'm3 6 6-3 6 3 6-3v15l-6 3-6-3-6 3ZM9 3v15m6-12v15',
  focus: 'M10 5a7 7 0 1 0 4 0M12 2v5m0 10v5M2 12h5m10 0h5M10 12h4',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0Zm-2 5 6 6',
  cube: 'm12 2 9 5v10l-9 5-9-5V7Zm-9 5 9 5 9-5m-9 5v10',
  code: 'm7 7-5 5 5 5m10-10 5 5-5 5M14 4l-4 16',
  file: 'M5 2h9l5 5v15H5Zm9 0v6h5M9 12h6m-6 4h4',
  edit: 'M4 16 17 3l4 4L8 20l-5 1Zm10-10 4 4',
  pin: 'M19 10c0 5-7 12-7 12S5 15 5 10a7 7 0 0 1 14 0ZM14 10a2 2 0 1 1-4 0 2 2 0 1 1 4 0Z',
  leftPanel: 'M3 4h18v16H3Zm6 0v16',
  rightPanel: 'M3 4h18v16H3Zm12 0v16',
  save: 'M4 3h12l5 5v13H4Zm4 0v7h8V3M8 21v-7h9v7',
  note: 'M4 4h16v11l-5 5H4Zm11 16v-5h5M8 9h8m-8 4h4',
  warning: 'M12 3 2 21h20ZM12 10v4m0 3v.2',
  path: 'M7 6a2 2 0 1 1-4 0 2 2 0 0 1 4 0Zm14 12a2 2 0 1 1-4 0 2 2 0 0 1 4 0ZM7 6h9a3 3 0 0 1 0 6H8a3 3 0 0 0 0 6h9',
  branch:
    'M7 6a2 2 0 1 1-4 0 2 2 0 0 1 4 0ZM7 18a2 2 0 1 1-4 0 2 2 0 0 1 4 0ZM5 8v8M21 6a2 2 0 1 1-4 0 2 2 0 0 1 4 0ZM5 15c2-6 13 1 14-7',
  remove: 'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7',
}
export type Icon = keyof typeof shapes
export function icon(name: Icon, size = 17) {
  return `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24"
    fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round">
    <path d="${shapes[name]}"/></svg>`
}
