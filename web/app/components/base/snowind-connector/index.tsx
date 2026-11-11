'use client'

import { Button } from '@langgenius/dify-ui/button'
import * as React from 'react'
import { useTranslation } from 'react-i18next'

type SnowindConnectorProps = {
  onSetting: () => void
  onFetch?: () => void
  bound?: boolean
}

const SnowindConnector = ({ onSetting, onFetch, bound = false }: SnowindConnectorProps) => {
  const { t } = useTranslation(['datasetCreation'])

  return (
    <div className="flex flex-col items-start rounded-2xl bg-workflow-process-bg p-6">
      <div className="mb-2 flex size-12 items-center justify-center rounded-[10px] border-[0.5px] border-components-card-border p-3 shadow-lg shadow-shadow-shadow-5">
        <span className="system-md-semibold text-text-secondary">SW</span>
      </div>
      <div className="mb-1 flex flex-col gap-y-1 pt-1 pb-3">
        <span className="system-md-semibold text-text-secondary">
          {bound
            ? t(($) => $['stepOne.snowindBoundTitle'], { ns: 'datasetCreation' })
            : t(($) => $['stepOne.snowindSyncTitle'], { ns: 'datasetCreation' })}
        </span>
        <div className="system-sm-regular text-text-tertiary">
          {bound
            ? t(($) => $['stepOne.snowindBoundTip'], { ns: 'datasetCreation' })
            : t(($) => $['stepOne.snowindSyncTip'], { ns: 'datasetCreation' })}
        </div>
      </div>
      {bound ? (
        <Button variant="primary" onClick={onFetch}>
          {t(($) => $['stepOne.snowindFetchData'], { ns: 'datasetCreation' })}
        </Button>
      ) : (
        <Button variant="primary" onClick={onSetting}>
          {t(($) => $['stepOne.connect'], { ns: 'datasetCreation' })}
        </Button>
      )}
    </div>
  )
}

export default React.memo(SnowindConnector)
