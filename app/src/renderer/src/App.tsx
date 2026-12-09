import { useState } from 'react'
import Home from './components/Home'
import Editor from './components/Editor'
import type { Project } from './types'

export default function App(): React.JSX.Element {
  const [project, setProject] = useState<Project | null>(null)

  return project ? (
    <Editor
      key={project.id}
      initial={project}
      onBack={() => setProject(null)}
    />
  ) : (
    <Home onOpen={(p) => setProject(p)} />
  )
}
