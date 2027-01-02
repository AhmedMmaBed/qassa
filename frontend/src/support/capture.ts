import { cover, coverStyles, reader } from './mask'

const WIDEST = 1600

/** A picture of what is on the screen now, with people's data covered. The tool that draws it is loaded only here. */
export async function takePicture(): Promise<HTMLCanvasElement> {
  const { domToCanvas } = await import('modern-screenshot')
  const w = window.innerWidth, h = window.innerHeight
  const may = reader()
  let covered = false
  const drawn = domToCanvas(document.body, {
    width: w, height: h, scale: Math.min(2, WIDEST / w, window.devicePixelRatio || 1), backgroundColor: getComputedStyle(document.body).backgroundColor || '#fff', timeout: 8000,
    style: { transform: `translateY(${-window.scrollY}px)`, transformOrigin: '0 0', margin: '0' },
    // our own dialog, and what is far below the screen (a long list would take many seconds)
    filter: (n) => !(n instanceof Element) || n.tagName !== 'DIALOG' && n.getBoundingClientRect().top < h + 400,
    onCloneNode: (copy) => { cover(copy as Element, may); covered = true },
    onCreateForeignObjectSvg: (svg) => { svg.querySelectorAll('style').forEach((s) => { s.textContent = coverStyles(s.textContent ?? '', may) }) },
  })
  const canvas = await Promise.race([drawn, new Promise<never>((_, no) => setTimeout(() => no(new Error('slow')), 15_000))])
  if (!covered) throw new Error('not covered')
  return canvas
}

export type Cover = { x: number; y: number; w: number; h: number }      // parts of the picture, 0 to 1

export function paint(to: HTMLCanvasElement, picture: HTMLCanvasElement, covers: Cover[]) {
  to.width = picture.width; to.height = picture.height
  const c = to.getContext('2d')!
  c.drawImage(picture, 0, 0)
  c.fillStyle = '#081510'
  for (const r of covers) c.fillRect(r.x * to.width, r.y * to.height, r.w * to.width, r.h * to.height)
}

/** The covers become part of the picture: nothing under them is sent. */
export function finished(picture: HTMLCanvasElement, covers: Cover[]): Promise<Blob | null> {
  const c = document.createElement('canvas')
  paint(c, picture, covers)
  return new Promise((ok) => c.toBlob(ok, 'image/jpeg', 0.8))
}
