// The Schneider product classes the auditor's findings map to: docs/schneider_classes.json, copied into
// src/data by `npm run data`.
import classes from '../../data/schneider_classes.json'

export type ClassId = 'apfc' | 'vfd_compressor'

export const classRow = (id: ClassId) => classes.rows.find((r) => r.id === id)
