import { getCurrentScope, onScopeDispose } from "vue"

export interface RequestGuard {
  next(): number
  active(token: number): boolean
  invalidate(): void
  readonly mounted: boolean
}

export function createRequestGuard(): RequestGuard {
  let generation = 0
  let disposed = false
  if (getCurrentScope()) {
    onScopeDispose(() => {
      disposed = true
      generation += 1
    })
  }
  return {
    next() {
      generation += 1
      return generation
    },
    active(token: number) {
      return !disposed && token === generation
    },
    invalidate() {
      generation += 1
    },
    get mounted() {
      return !disposed
    },
  }
}
