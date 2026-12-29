// Episode 11 - Azure side of the release pipeline (hybrid recording setup).
// One release environment in Azure: production. Gates 3-5 run offline in GitHub Actions; the production job,
// behind the recorded approval, is the only thing that reaches Azure. It creates a Foundry agent version and
// writes the release record to immutable storage.
// Deploy with setup/01_azure.sh (or: az deployment group create -g <rg> -f infra/main.bicep -p ...).

targetScope = 'resourceGroup'

@description('Short app name used in resource names: 3-10 lowercase letters or digits.')
@minLength(3)
@maxLength(10)
param prefix string

param location string = resourceGroup().location

@description('OIDC subjects the production identity trusts. One per GitHub subject format, each ending in :environment:production.')
@minLength(1)
param githubSubjects array

@description('Model behind the narrative agent. Check availability: az cognitiveservices model list -l <region>')
param agentModelName string = 'gpt-5.4-mini'
param agentModelVersion string = '2026-03-17'

@allowed([ 'GlobalStandard', 'DataZoneStandard', 'Standard' ])
param deploymentSku string = 'GlobalStandard'

@description('Capacity in thousands of tokens per minute.')
param agentCapacity int = 30

@description('Object id of the presenter (az ad signed-in-user show --query id). Gets Foundry User on production so the agent versions can be shown in the Foundry portal. Demo convenience only.')
param presenterPrincipalId string = ''

param deployReleaseRecordStore bool = true

@description('Days each release record is locked against change or deletion. Keep short for a demo; the policy stays unlocked.')
@minValue(1)
param releaseRecordRetentionDays int = 1

var recordsAccountName = 'st${prefix}prod'
var tags = {
  workload: 'p2p-ep11-narrative-agent'
  'data-classification': 'synthetic-only'
}

module production 'modules/environment.bicep' = {
  name: 'ep11-env-production'
  params: {
    envName: 'production'
    location: location
    accountName: 'aif-${prefix}-prod'
    projectName: 'proj-${prefix}-prod'
    identityName: 'id-${prefix}-prod'
    agentDeploymentName: agentModelName
    judgeDeploymentName: 'judge-not-deployed'
    githubSubjects: githubSubjects
    agentModelName: agentModelName
    agentModelVersion: agentModelVersion
    judgeModelName: agentModelName
    judgeModelVersion: agentModelVersion
    deploymentSku: deploymentSku
    agentCapacity: agentCapacity
    judgeCapacity: 1
    deployJudge: false
    presenterPrincipalId: presenterPrincipalId
    tags: tags
  }
}

// ---------------------------------------------------------------- release-record store (Gate 7)
var storageBlobDataContributor = 'ba92f5b4-2d11-453d-a403-e96b0029c9fe'

resource records 'Microsoft.Storage/storageAccounts@2023-05-01' = if (deployReleaseRecordStore) {
  name: recordsAccountName
  location: location
  kind: 'StorageV2'
  sku: { name: 'Standard_LRS' }
  tags: tags
  properties: {
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false // Entra ID only
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
    // Version-level WORM: a written release record cannot be altered or deleted until retention ends.
    immutableStorageWithVersioning: {
      enabled: true
      immutabilityPolicy: {
        immutabilityPeriodSinceCreationInDays: releaseRecordRetentionDays
        state: 'Unlocked'
        allowProtectedAppendWrites: false
      }
    }
  }
}

resource recordsBlob 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = if (deployReleaseRecordStore) {
  parent: records
  name: 'default'
  properties: {
    isVersioningEnabled: true
  }
}

resource recordsContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = if (deployReleaseRecordStore) {
  parent: recordsBlob
  name: 'release-records'
  properties: {
    publicAccess: 'None'
  }
}

// Only the production identity may write release records, and only to this container.
resource recordsWriter 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (deployReleaseRecordStore) {
  name: guid(resourceGroup().id, prefix, 'release-records', 'production', storageBlobDataContributor)
  scope: recordsContainer
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', storageBlobDataContributor)
    principalId: production.outputs.identityPrincipalId
    principalType: 'ServicePrincipal'
  }
}

output environments array = [
  {
    name: production.outputs.envName
    accountName: production.outputs.accountName
    projectName: 'proj-${prefix}-prod'
    clientId: production.outputs.clientId
    openAiEndpoint: production.outputs.openAiEndpoint
    projectEndpoint: production.outputs.projectEndpoint
    agentDeployment: production.outputs.agentDeploymentName
    judgeDeployment: production.outputs.judgeDeploymentName
  }
]
output releaseRecordAccount string = deployReleaseRecordStore ? recordsAccountName : ''
