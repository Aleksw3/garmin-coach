import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import {
  addCommutePlace,
  deleteCommutePlace,
  fetchCommutePlaces,
  type CommutePlaceInput,
  type CommutePlaces,
  type PlaceSuggestion,
} from '../api'
import { shortDate } from '../format'
import { Card } from './Card'

const INPUT = 'w-full rounded-lg border border-line bg-page px-2 py-1.5 text-base text-primary sm:text-sm'
const QUIET_BUTTON = 'rounded-lg border border-line px-3 py-1.5 text-sm text-primary hover:bg-raised'

function coordinates(lat: number, lon: number): string {
  return `${lat.toFixed(4)}, ${lon.toFixed(4)}`
}

function parseCoordinates(text: string): { lat: number; lon: number } | null {
  const parts = text.split(/[\s,;]+/).filter(Boolean).map(Number)
  if (parts.length !== 2 || parts.some(Number.isNaN)) return null
  const [lat, lon] = parts
  if (Math.abs(lat) > 90 || Math.abs(lon) > 180) return null
  return { lat, lon }
}

function MapLink({ lat, lon }: { lat: number; lon: number }) {
  return (
    <a
      href={`https://www.openstreetmap.org/?mlat=${lat}&mlon=${lon}#map=16/${lat}/${lon}`}
      target="_blank"
      rel="noreferrer"
      className="text-accent"
    >
      Show on a map
    </a>
  )
}

function Suggestion({ place, onAdd }: { place: PlaceSuggestion; onAdd: (place: CommutePlaceInput) => void }) {
  const [name, setName] = useState('')
  const submit = (event: FormEvent) => {
    event.preventDefault()
    onAdd({ name: name.trim(), lat: place.lat, lon: place.lon })
  }
  return (
    <li className="border-t border-line py-2">
      <p className="tabular text-xs text-secondary">
        {place.visits} ride starts and ends
        {place.last_visit && `, last on ${shortDate(place.last_visit)}`}. <MapLink lat={place.lat} lon={place.lon} />
      </p>
      <form onSubmit={submit} className="mt-1 flex gap-2">
        <input
          value={name}
          onChange={(event) => setName(event.target.value)}
          required
          maxLength={60}
          placeholder="Name, such as Home or Office"
          aria-label={`Name for the place at ${coordinates(place.lat, place.lon)}`}
          className={INPUT}
        />
        <button type="submit" className={QUIET_BUTTON}>
          Add
        </button>
      </form>
    </li>
  )
}

function CoordinateForm({ onAdd }: { onAdd: (place: CommutePlaceInput) => void }) {
  const [name, setName] = useState('')
  const [text, setText] = useState('')
  const [invalid, setInvalid] = useState(false)
  const submit = (event: FormEvent) => {
    event.preventDefault()
    const point = parseCoordinates(text)
    setInvalid(point === null)
    if (point === null) return
    onAdd({ name: name.trim(), ...point })
    setName('')
    setText('')
  }
  return (
    <form onSubmit={submit} className="mt-2 flex flex-wrap items-end gap-2">
      <label className="min-w-0 flex-1 text-xs text-muted">
        <span className="mb-1 block">Name</span>
        <input value={name} onChange={(event) => setName(event.target.value)} required maxLength={60} className={INPUT} />
      </label>
      <label className="min-w-0 flex-1 text-xs text-muted">
        <span className="mb-1 block">Latitude, longitude</span>
        <input
          value={text}
          onChange={(event) => setText(event.target.value)}
          required
          placeholder="59.9139, 10.7522"
          className={INPUT}
        />
      </label>
      <button type="submit" className={QUIET_BUTTON}>
        Add
      </button>
      {invalid && (
        <span className="w-full text-xs text-critical">Write the latitude and the longitude as two decimal numbers.</span>
      )}
    </form>
  )
}

export function CommutePlacesCard() {
  const queryClient = useQueryClient()
  const places = useQuery({ queryKey: ['commute-places'], queryFn: fetchCommutePlaces })
  const onSuccess = (data: CommutePlaces) => {
    queryClient.setQueryData(['commute-places'], data)
    for (const key of ['today', 'trends', 'calendar', 'season', 'zone-weeks']) {
      void queryClient.invalidateQueries({ queryKey: [key] })
    }
  }
  const add = useMutation({ mutationFn: addCommutePlace, onSuccess })
  const remove = useMutation({ mutationFn: deleteCommutePlace, onSuccess })
  const data = places.data
  if (!data) return null
  const error = add.error ?? remove.error
  return (
    <Card title="Commute places" subtitle="A bike ride from one saved place to another counts as a commute">
      {data.places.length === 0 ? (
        <p className="text-sm text-secondary">None saved yet.</p>
      ) : (
        <ul className="text-sm">
          {data.places.map((place) => (
            <li key={place.id} className="flex items-center justify-between gap-3 border-t border-line py-1.5 first:border-t-0">
              <span className="min-w-0">
                <span className="text-primary">{place.name}</span>
                <span className="tabular block text-xs text-muted">
                  {coordinates(place.lat, place.lon)}. <MapLink lat={place.lat} lon={place.lon} />
                </span>
              </span>
              <button
                type="button"
                onClick={() => remove.mutate(place.id)}
                aria-label={`Remove ${place.name}`}
                className={QUIET_BUTTON}
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
      )}
      <p className="mt-3 text-xs text-muted">
        {data.uses_saved_places
          ? `${data.commutes} rides are tagged as commutes. A ride counts when it starts within 400 m of one place and ends within 400 m of another.`
          : `Save your home and each office. Until two places are saved, the app uses the two places where the most rides start and end. ${data.commutes} rides are tagged as commutes now.`}
      </p>
      {error && <p className="mt-2 text-xs text-critical">{error.message}</p>}
      {data.suggestions.length > 0 && (
        <>
          <h3 className="mt-4 text-xs font-semibold text-primary">Places your rides start and end</h3>
          <ul className="mt-1">
            {data.suggestions.map((place) => (
              <Suggestion key={`${place.lat} ${place.lon}`} place={place} onAdd={add.mutate} />
            ))}
          </ul>
        </>
      )}
      <details className="mt-3 text-xs text-muted">
        <summary className="cursor-pointer select-none">Add a place from coordinates</summary>
        <CoordinateForm onAdd={add.mutate} />
      </details>
    </Card>
  )
}
