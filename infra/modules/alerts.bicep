// Azure Monitor alerts for the hosted app (US-11). Prometheus and Grafana cover the app
// locally; these watch the real app in Azure, including CPU and memory.
//
// Thresholds are set against the container's limits (0.25 CPU, 0.5 GiB memory), so an
// alert fires at about 80% of what the app is allowed to use, before it runs out.
// Each alert's description points to the matching section of docs/runbook.md.

param environmentName string
param tags object
param appId string

@description('Email address for alert notifications. Empty = alerts still show in the portal, but no email.')
param alertEmail string = ''

var sendEmail = !empty(alertEmail)

resource actionGroup 'Microsoft.Insights/actionGroups@2023-01-01' = if (sendEmail) {
  name: 'ag-quiz-${environmentName}'
  location: 'global'
  tags: tags
  properties: {
    groupShortName: 'quiz-${take(environmentName, 7)}'
    enabled: true
    emailReceivers: [
      {
        name: 'on-call'
        emailAddress: alertEmail
        useCommonAlertSchema: true
      }
    ]
  }
}

var alerts = [
  {
    name: 'cpu-high'
    description: 'CPU above 80% of the 0.25 core limit for 5 minutes. Runbook: QuizSlowResponses.'
    severity: 2
    metricName: 'UsageNanoCores'
    aggregation: 'Average'
    operator: 'GreaterThan'
    threshold: 200000000 // 0.2 cores, in nanocores
    dimensions: []
  }
  {
    name: 'memory-high'
    description: 'Memory above about 80% of the 0.5 GiB limit for 5 minutes. Runbook: QuizSlowResponses.'
    severity: 2
    metricName: 'WorkingSetBytes'
    aggregation: 'Average'
    operator: 'GreaterThan'
    threshold: 419430400 // 400 MiB
    dimensions: []
  }
  {
    name: 'server-errors'
    description: 'More than 10 server errors (5xx) in 5 minutes. Runbook: QuizHighErrorRate.'
    severity: 1
    metricName: 'Requests'
    aggregation: 'Total'
    operator: 'GreaterThan'
    threshold: 10
    dimensions: [
      {
        name: 'statusCodeCategory'
        operator: 'Include'
        values: [
          '5xx'
        ]
      }
    ]
  }
  {
    name: 'no-replicas'
    description: 'No copies of the app running, so nobody can play. Runbook: QuizAppDown.'
    severity: 0
    metricName: 'Replicas'
    aggregation: 'Minimum'
    operator: 'LessThan'
    threshold: 1
    dimensions: []
  }
  {
    name: 'restarts'
    description: 'A copy of the app restarted more than twice: it may be crashing in a loop. Runbook: QuizAppDown.'
    severity: 1
    metricName: 'RestartCount'
    aggregation: 'Maximum'
    operator: 'GreaterThan'
    threshold: 2
    dimensions: []
  }
]

resource metricAlerts 'Microsoft.Insights/metricAlerts@2018-03-01' = [for alert in alerts: {
  name: 'alert-quiz-${environmentName}-${alert.name}'
  location: 'global'
  tags: tags
  properties: {
    description: alert.description
    severity: alert.severity
    enabled: true
    scopes: [
      appId
    ]
    evaluationFrequency: 'PT1M'
    windowSize: 'PT5M'
    autoMitigate: true
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          criterionType: 'StaticThresholdCriterion'
          name: alert.name
          metricNamespace: 'Microsoft.App/containerApps'
          metricName: alert.metricName
          timeAggregation: alert.aggregation
          operator: alert.operator
          threshold: alert.threshold
          dimensions: alert.dimensions
        }
      ]
    }
    actions: sendEmail ? [
      {
        actionGroupId: actionGroup!.id
      }
    ] : []
  }
}]
