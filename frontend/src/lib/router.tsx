"use client"

import NextLink from "next/link"
import { useParams as useNextParams, usePathname, useRouter } from "next/navigation"
import { useEffect, type ComponentProps } from "react"

type LinkProps = Omit<ComponentProps<typeof NextLink>, "href"> & { to: string }

export function Link({ to, ...props }: LinkProps) {
  return <NextLink href={to} {...props} />
}

export function useNavigate() {
  const router = useRouter()
  return (to: string) => router.push(to)
}

export function useLocation() {
  return { pathname: usePathname() || "/" }
}

export function useParams() {
  const params = useNextParams()
  const id = params?.id
  return { id: Array.isArray(id) ? id[0] : id }
}

export function Navigate({ to }: { to: string; replace?: boolean }) {
  const router = useRouter()
  useEffect(() => {
    router.replace(to)
  }, [router, to])
  return null
}
