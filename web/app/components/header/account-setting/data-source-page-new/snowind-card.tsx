'use client'

import { Button } from '@langgenius/dify-ui/button'
import { Input } from '@langgenius/dify-ui/input'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { toast } from '@/app/notifications'
import { consoleClient, consoleQuery } from '@/service/console'

const SnowindCard = () => {
  const { t } = useTranslation(['common', 'datasetCreation'])
  const queryClient = useQueryClient()
  const [baseUrl, setBaseUrl] = useState('http://host.docker.internal:3020')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [showForm, setShowForm] = useState(false)

  const { data, isLoading } = useQuery(consoleQuery.apiKeyAuth.dataSource.get.queryOptions())
  const snowindBindings = useMemo(
    () => (data?.sources ?? []).filter((item) => item.provider === 'snowind' && !item.disabled),
    [data?.sources],
  )

  const invalidate = useCallback(() => {
    void queryClient.invalidateQueries({
      queryKey: consoleQuery.apiKeyAuth.dataSource.get.queryKey(),
    })
  }, [queryClient])

  const bindMutation = useMutation({
    mutationFn: async () => {
      const useApiKey = apiKey.trim().length > 0
      await consoleClient.apiKeyAuth.dataSource.binding.post({
        body: {
          category: 'document',
          provider: 'snowind',
          credentials: {
            auth_type: useApiKey ? 'bearer' : 'password',
            config: {
              api_key: useApiKey ? apiKey.trim() : password,
              base_url: baseUrl.trim(),
              ...(useApiKey ? {} : { email: email.trim() }),
            },
          },
        },
      })
    },
    onSuccess: () => {
      toast.success(t(($) => $['api.success'], { ns: 'common' }))
      setShowForm(false)
      setPassword('')
      setApiKey('')
      invalidate()
    },
    onError: (error: Error) => {
      toast.error(error.message || t(($) => $.error, { ns: 'common' }))
    },
  })

  const deleteMutation = useMutation({
    mutationFn: async (bindingId: string) => {
      await consoleClient.apiKeyAuth.dataSource.byBindingId.delete({
        params: { binding_id: bindingId },
      })
    },
    onSuccess: () => {
      toast.success(t(($) => $['api.success'], { ns: 'common' }))
      invalidate()
    },
    onError: (error: Error) => {
      toast.error(error.message || t(($) => $.error, { ns: 'common' }))
    },
  })

  return (
    <div className="rounded-xl border-[0.5px] border-components-card-border bg-components-card-bg p-4 shadow-xs">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="system-md-semibold text-text-secondary">SnoWind</div>
          <div className="system-sm-regular mt-1 text-text-tertiary">
            {t(($) => $['dataSource.snowind.description'], { ns: 'common' })}
          </div>
        </div>
        {!showForm && (
          <Button variant="secondary" onClick={() => setShowForm(true)}>
            {t(($) => $['dataSource.snowind.configure'], { ns: 'common' })}
          </Button>
        )}
      </div>

      {isLoading && (
        <div className="system-sm-regular mt-3 text-text-tertiary">
          {t(($) => $.loading, { ns: 'common' })}
        </div>
      )}

      {snowindBindings.length > 0 && (
        <ul className="mt-3 space-y-2">
          {snowindBindings.map((binding) => (
            <li
              key={binding.id}
              className="flex items-center justify-between rounded-lg bg-background-section-burn px-3 py-2"
            >
              <span className="system-sm-regular text-text-secondary">
                {t(($) => $['dataSource.snowind.bound'], { ns: 'common' })} · {binding.id.slice(0, 8)}
              </span>
              <Button
                size="small"
                variant="ghost"
                loading={deleteMutation.isPending}
                onClick={() => deleteMutation.mutate(binding.id)}
              >
                {t(($) => $['operation.remove'], { ns: 'common' })}
              </Button>
            </li>
          ))}
        </ul>
      )}

      {showForm && (
        <div className="mt-4 space-y-3 rounded-lg border border-divider-subtle p-3">
          <div>
            <label className="system-xs-medium mb-1 block text-text-secondary">
              {t(($) => $['dataSource.snowind.baseUrl'], { ns: 'common' })}
            </label>
            <Input value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} />
          </div>
          <div>
            <label className="system-xs-medium mb-1 block text-text-secondary">
              {t(($) => $['dataSource.snowind.apiKey'], { ns: 'common' })}
            </label>
            <Input
              type="password"
              value={apiKey}
              onChange={(event) => setApiKey(event.target.value)}
              placeholder={t(($) => $['dataSource.snowind.apiKeyPlaceholder'], { ns: 'common' })}
            />
          </div>
          <div className="system-xs-regular text-text-tertiary">
            {t(($) => $['dataSource.snowind.orPassword'], { ns: 'common' })}
          </div>
          <div>
            <label className="system-xs-medium mb-1 block text-text-secondary">
              {t(($) => $['dataSource.snowind.email'], { ns: 'common' })}
            </label>
            <Input value={email} onChange={(event) => setEmail(event.target.value)} disabled={!!apiKey} />
          </div>
          <div>
            <label className="system-xs-medium mb-1 block text-text-secondary">
              {t(($) => $['dataSource.snowind.password'], { ns: 'common' })}
            </label>
            <Input
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              disabled={!!apiKey}
            />
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setShowForm(false)}>
              {t(($) => $['operation.cancel'], { ns: 'common' })}
            </Button>
            <Button
              variant="primary"
              loading={bindMutation.isPending}
              disabled={!baseUrl.trim() || (!apiKey.trim() && (!email.trim() || !password))}
              onClick={() => bindMutation.mutate()}
            >
              {t(($) => $['operation.save'], { ns: 'common' })}
            </Button>
          </div>
        </div>
      )}
    </div>
  )
}

export default SnowindCard
