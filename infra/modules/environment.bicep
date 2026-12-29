// One release environment (dev, staging or production) for the narrative agent.
// Each environment is its own Foundry resource + project, reached only by its own workload identity,
// so the production identity -- usable only from the GitHub 'production' environment, behind the
// recorded approval -- is the only thing that can create agent versions in production.

@description('dev, staging or production. Must match the GitHub environment name exactly.')
param envName string
param location string
@description('Foundry resource name; also its custom subdomain, so it must be globally unique.')
param accountName string
param projectName string
param identityName string
@description('OIDC subjects this identity trusts (GitHub legacy and immutable formats), each ending in :environment:<envName>.')
param githubSubjects array
param agentModelName string
param agentModelVersion string
param judgeModelName string
param judgeModelVersion string
param deploymentSku string
param agentCapacity int
param judgeCapacity int
@description('Deploy the evaluation judge model here (only the environment that runs Gate 4 needs it).')
param deployJudge bool
@description('Object id of the presenter, granted Foundry User (demo convenience: view agent versions in the portal). Empty = skip.')
param presenterPrincipalId string = ''
param agentDeploymentName string
param judgeDeploymentName string
param tags object = {}

// Foundry User (formerly Azure AI User): data actions on the Foundry resource, no management rights.
var foundryUserRoleId = '53ca6127-db72-4b80-b1b0-d745d6d5456d'

resource account 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: accountName
  location: location
  kind: 'AIServices'
  sku: { name: 'S0' }
  identity: { type: 'SystemAssigned' }
  tags: union(tags, { environment: envName })
  properties: {
    customSubDomainName: accountName
    allowProjectManagement: true
    disableLocalAuth: true // Entra ID only: no keys to leak or store in GitHub
    publicNetworkAccess: 'Enabled'
  }
}

resource project 'Microsoft.CognitiveServices/accounts/projects@2025-06-01' = {
  parent: account
  name: projectName
  location: location
  identity: { type: 'SystemAssigned' }
  tags: union(tags, { environment: envName })
  properties: {
    displayName: 'Narrative agent (${envName})'
    description: 'P2P Episode 11 - narrative agent release environment: ${envName}'
  }
}

resource agentDeployment 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = {
  parent: account
  name: agentDeploymentName
  sku: {
    name: deploymentSku
    capacity: agentCapacity
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: agentModelName
      version: agentModelVersion
    }
  }
  dependsOn: [ project ]
}

// Deployments on one Foundry resource must be created one at a time.
resource judgeDeployment 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = if (deployJudge) {
  parent: account
  name: judgeDeploymentName
  sku: {
    name: deploymentSku
    capacity: judgeCapacity
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: judgeModelName
      version: judgeModelVersion
    }
  }
  dependsOn: [ agentDeployment ]
}

// Workload identity for this environment: GitHub OIDC, no stored secrets.
resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: identityName
  location: location
  tags: union(tags, { environment: envName })
}

// Federated credentials on one identity must be written one at a time.
@batchSize(1)
resource githubFederation 'Microsoft.ManagedIdentity/userAssignedIdentities/federatedIdentityCredentials@2023-01-31' = [for (subject, i) in githubSubjects: {
  parent: identity
  name: 'github-${envName}-${i}'
  properties: {
    issuer: 'https://token.actions.githubusercontent.com'
    // Only a job running in THIS GitHub environment can exchange its token for this identity.
    subject: subject
    audiences: [ 'api://AzureADTokenExchange' ]
  }
}]

resource identityFoundryUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(account.id, identity.id, foundryUserRoleId)
  scope: account
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', foundryUserRoleId)
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// The project's own identity needs data access to the resource (the portal adds this automatically; IaC must).
resource projectFoundryUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(account.id, project.id, foundryUserRoleId)
  scope: account
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', foundryUserRoleId)
    principalId: project.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

resource presenterFoundryUser 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(presenterPrincipalId)) {
  name: guid(account.id, presenterPrincipalId, foundryUserRoleId)
  scope: account
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', foundryUserRoleId)
    principalId: presenterPrincipalId
    principalType: 'User'
  }
}

output envName string = envName
output accountName string = account.name
output openAiEndpoint string = 'https://${accountName}.openai.azure.com'
output projectEndpoint string = 'https://${accountName}.services.ai.azure.com/api/projects/${projectName}'
output clientId string = identity.properties.clientId
output identityPrincipalId string = identity.properties.principalId
output agentDeploymentName string = agentDeployment.name
output judgeDeploymentName string = deployJudge ? judgeDeploymentName : ''
