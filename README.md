# AWS EC2 Automated Start/Stop using AWS Lambda, EventBridge and SNS

## 1. Project Overview

This project automates the starting and stopping of Amazon EC2 instances using AWS Lambda and Amazon EventBridge Scheduler.

The objective is to reduce unnecessary EC2 running costs by automatically managing development instances according to a predefined schedule.

The solution uses tag-based resource selection, so only explicitly tagged instances are affected. Production instances remain excluded.

### Key Features

- Automatically start development EC2 instances at 9:00 AM IST.
- Automatically stop development EC2 instances at 9:00 PM IST.
- Identify instances dynamically using EC2 tags.
- Send email notifications using Amazon SNS.
- Monitor Lambda execution through Amazon CloudWatch Logs.
- Apply IAM least-privilege permissions.
- Use Python and Boto3 for AWS automation.

## 2. Architecture

### AWS Services Used

| AWS Service | Purpose                                                             |
|-------------|---------------------------------------------------------------------|
| Amazon EC2  | Hosts Ubuntu development and production instances                   |
| AWS Lambda  | Executes Python automation functions                                |
| Amazon EventBridge Scheduler | Triggers Lambda functions at scheduled times       |
| Amazon SNS  | Sends email notifications                                           |
| AWS IAM     | Controls permissions for Lambda and EventBridge                     |
| Amazon CloudWatch | Stores Lambda execution logs                                  |

### Architecture Flow

**Morning – 9:00 AM IST**

1. EventBridge Scheduler triggers the `ec2-auto-start` Lambda function.
2. Lambda queries EC2 instances using the configured tag.
3. It identifies instances in the `stopped` state.
4. Boto3 submits start requests for matching instances.
5. Lambda publishes an SNS notification.

**Evening – 9:00 PM IST**

1. EventBridge Scheduler triggers the `ec2-auto-stop` Lambda function.
2. Lambda queries EC2 instances using the configured tag.
3. It identifies instances in the `running` state.
4. Boto3 submits stop requests for matching instances.
5. Lambda publishes an SNS notification.

## 3. Prerequisites

Before starting, ensure you have:

- An active AWS account.
- Access to AWS Management Console.
- Basic knowledge of EC2, IAM and Lambda.
- Familiarity with Python.
- An AWS region selected for deployment.

**Project configuration**

- AWS Region: `us-east-2` (Ohio)
- Lambda Runtime: Python 3.13
- Operating System: Ubuntu
- Automation Timezone: Asia/Kolkata

## 4. Step 1 – Create EC2 Instances

Launch three Ubuntu EC2 instances.

| Instance | Environment | AutoStop |
|---|---|---|
| EC2 Instance 1 | Dev | true |
| EC2 Instance 2 | Dev | true |
| EC2 Instance 3 | Prod | Not configured |

### Configure EC2 Tags

Navigate to:

EC2 → Instances → Select development instances → Manage Tags.

Add the following tag to both development instances:

| Key      | Value |
|--------- |-------|
| AutoStop | true  |

Do not add this tag to the production instance.

**Why use tags?**

Instead of hardcoding EC2 instance IDs in Lambda, we dynamically identify resources using tags.

This makes the automation reusable when additional development instances are created.

## 5. Step 2 – Create an SNS Topic

Navigate to:

Amazon SNS → Topics → Create topic.

Configure:

- Type: Standard
- Name: `ec2-automation-notifications`

Create the topic.

### Create an Email Subscription

1. Open the newly created SNS topic.
2. Select Create subscription.
3. Protocol: Email.
4. Endpoint: Your email address.
5. Create subscription.

Open the confirmation email sent by AWS and click Confirm subscription.

Copy the SNS Topic ARN. We will use it in both Lambda functions.

## 6. Step 3 – Create IAM Policies

We use separate execution roles and policies for the Start and Stop Lambda functions.

This ensures that each function receives only the permissions required for its operation.

### A. EC2 Stop Policy

Policy name: `EC2-Stop-Instances`

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "DescribeEC2Instances",
      "Effect": "Allow",
      "Action": "ec2:DescribeInstances",
      "Resource": "*"
    },
    {
      "Sid": "StopTaggedEC2Instances",
      "Effect": "Allow",
      "Action": "ec2:StopInstances",
      "Resource": "*",
      "Condition": {
        "StringEquals": {
          "ec2:ResourceTag/AutoStop": "true"
        }
      }
    }
  ]
}
```

### B. EC2 Start Policy

Policy name: `EC2-Start-Instances`

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "DescribeEC2Instances",
      "Effect": "Allow",
      "Action": "ec2:DescribeInstances",
      "Resource": "*"
    },
    {
      "Sid": "StartTaggedEC2Instances",
      "Effect": "Allow",
      "Action": "ec2:StartInstances",
      "Resource": "*",
      "Condition": {
        "StringEquals": {
          "ec2:ResourceTag/AutoStop": "true"
        }
      }
    }
  ]
}
```

### C. SNS Publish Policy

Create a separate SNS policy.

Policy name: `SNS-Publish-Notifications`

Replace `YOUR_SNS_TOPIC_ARN` with your actual topic ARN.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "PublishSNSNotifications",
      "Effect": "Allow",
      "Action": "sns:Publish",
      "Resource": "YOUR_SNS_TOPIC_ARN"
    }
  ]
}
```

### Attach IAM Policies

For the `ec2-auto-stop` execution role:

- EC2-Stop-Instances
- SNS-Publish-Notifications
- AWSLambdaBasicExecutionRole

For the `ec2-auto-start` execution role:

- EC2-Start-Instances
- SNS-Publish-Notifications
- AWSLambdaBasicExecutionRole

Note: `AWSLambdaBasicExecutionRole` provides permissions for writing logs to CloudWatch.

## 7. Step 4 – Create the EC2 Auto-Stop Lambda Function

Navigate to:

AWS Lambda → Create function.

Configure:

| Setting       | Value                              |
|---------------|------------------------------------|
| Function name | ec2-auto-stop                      |
| Runtime       | Python 3.13                        |
| Architecture  | x86_64                             |
| Execution role| newly created Stop execution role  |

### Configure Environment Variables

Navigate to:

Configuration → Environment variables.

Add:

| Key       | Value              |
|-----------|--------------------|
| TAG_KEY   | AutoStop           |
| TAG_VALUE | true               |
| TOPIC_ARN | Your SNS Topic ARN |

### Python Code – ec2-auto-stop

```python
import os
import boto3

ec2 = boto3.client("ec2")
sns = boto3.client("sns")

TAG_KEY = os.environ.get("TAG_KEY", "AutoStop")
TAG_VALUE = os.environ.get("TAG_VALUE", "true")
TOPIC_ARN = os.environ.get("TOPIC_ARN")


def lambda_handler(event, context):
    try:
        # Find every running instance that carries our tag
        paginator = ec2.get_paginator("describe_instances")
        pages = paginator.paginate(
            Filters=[
                {"Name": f"tag:{TAG_KEY}", "Values": [TAG_VALUE]},
                {"Name": "instance-state-name", "Values": ["running"]},
            ]
        )

        instance_ids = [
            i["InstanceId"]
            for page in pages
            for r in page["Reservations"]
            for i in r["Instances"]
        ]

        if not instance_ids:
            message = f"No running instances tagged {TAG_KEY}={TAG_VALUE}. Nothing to stop."

            if TOPIC_ARN:
                sns.publish(
                    TopicArn=TOPIC_ARN,
                    Subject="EC2 Auto-Stop: No Instances Found",
                    Message=message,
                )

            print(message)
            return {"stopped": []}

        ec2.stop_instances(InstanceIds=instance_ids)
        print(f"Stopping {len(instance_ids)} instance(s): {instance_ids}")

        # Email the team through SNS
        if TOPIC_ARN:
            sns.publish(
                TopicArn=TOPIC_ARN,
                Subject=f"Stopped {len(instance_ids)} dev server(s)",
                Message="ec2-auto-stop stopped these instances:\n" + "\n".join(instance_ids),
            )
            print("Notification sent to SNS")

        return {"stopped": instance_ids}

    except Exception as error:
        if TOPIC_ARN:
            sns.publish(
                TopicArn=TOPIC_ARN,
                Subject="EC2 Auto-Stop: Execution Failed",
                Message=f"EC2 auto-stop failed.\nError: {str(error)}",
            )
        raise
```

Click Deploy.

## 8. Step 5 – Create the EC2 Auto-Start Lambda Function

Create another Lambda function.

Configure:

| Setting | Value |
|---|---|
| Function name | ec2-auto-start |
| Runtime | Python 3.13 |
| Architecture | x86_64 |
| Execution role | Newly created Start execution role |

### Configure Environment Variables

| Key | Value |
|---|---|
| TAG_KEY | AutoStop |
| TAG_VALUE | true |
| TOPIC_ARN | Your SNS Topic ARN |

### Python Code – ec2-auto-start

```python
import os
import boto3

ec2 = boto3.client("ec2")
sns = boto3.client("sns")

TAG_KEY = os.environ.get("TAG_KEY", "AutoStop")
TAG_VALUE = os.environ.get("TAG_VALUE", "true")
TOPIC_ARN = os.environ.get("TOPIC_ARN")


def lambda_handler(event, context):
    try:
        # Find every stopped instance that carries our tag
        paginator = ec2.get_paginator("describe_instances")
        pages = paginator.paginate(
            Filters=[
                {"Name": f"tag:{TAG_KEY}", "Values": [TAG_VALUE]},
                {"Name": "instance-state-name", "Values": ["stopped"]},
            ]
        )

        instance_ids = [
            i["InstanceId"]
            for page in pages
            for r in page["Reservations"]
            for i in r["Instances"]
        ]

        if not instance_ids:
            message = f"No stopped instances tagged {TAG_KEY}={TAG_VALUE}. Nothing to start."

            if TOPIC_ARN:
                sns.publish(
                    TopicArn=TOPIC_ARN,
                    Subject="EC2 Auto-Start: No Instances Found",
                    Message=message,
                )

            print(message)
            return {"started": []}

        ec2.start_instances(InstanceIds=instance_ids)
        print(f"Starting {len(instance_ids)} instance(s): {instance_ids}")

        # Email the team through SNS
        if TOPIC_ARN:
            sns.publish(
                TopicArn=TOPIC_ARN,
                Subject=f"Started {len(instance_ids)} dev server(s)",
                Message="ec2-auto-start started these instances:\n" + "\n".join(instance_ids),
            )
            print("Notification sent to SNS")

        return {"started": instance_ids}

    except