# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
# WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
# License for the specific language governing permissions and limitations
# under the License.

from unittest import mock

from magnum.common import context
from magnum.common import exception
from magnum.drivers.common import driver
from magnum import objects
from magnum.tests import base


class ConcreteDriver(driver.Driver):
    """A minimal concrete subclass used to exercise Driver's own defaults.

    Each abstract method here simply calls through to the base class
    implementation via super(), so calling these methods on an instance
    of this class executes (and thus covers) the code living in
    magnum/drivers/common/driver.py.
    """

    @property
    def provides(self):
        return super(ConcreteDriver, self).provides

    def create_cluster(self, context, cluster, cluster_create_timeout):
        return super(ConcreteDriver, self).create_cluster(
            context, cluster, cluster_create_timeout)

    def update_cluster(self, context, cluster, scale_manager=None,
                       rollback=False):
        return super(ConcreteDriver, self).update_cluster(
            context, cluster, scale_manager, rollback)

    def upgrade_cluster(self, context, cluster, cluster_template,
                        max_batch_size, nodegroup, scale_manager=None,
                        rollback=False):
        return super(ConcreteDriver, self).upgrade_cluster(
            context, cluster, cluster_template, max_batch_size, nodegroup,
            scale_manager, rollback)

    def delete_cluster(self, context, cluster):
        return super(ConcreteDriver, self).delete_cluster(context, cluster)

    def resize_cluster(self, context, cluster, resize_manager, node_count,
                       nodes_to_remove, nodegroup=None):
        return super(ConcreteDriver, self).resize_cluster(
            context, cluster, resize_manager, node_count, nodes_to_remove,
            nodegroup)

    def create_nodegroup(self, context, cluster, nodegroup):
        return super(ConcreteDriver, self).create_nodegroup(
            context, cluster, nodegroup)

    def update_nodegroup(self, context, cluster, nodegroup):
        return super(ConcreteDriver, self).update_nodegroup(
            context, cluster, nodegroup)

    def delete_nodegroup(self, context, cluster, nodegroup):
        return super(ConcreteDriver, self).delete_nodegroup(
            context, cluster, nodegroup)


class TestGetDefaultDriver(base.TestCase):

    def _make_entry_point(self, name):
        ep = mock.MagicMock()
        ep.name = name
        cls = mock.MagicMock()
        return ep, cls

    @mock.patch.object(driver.Driver, 'load_entry_points', autospec=True)
    def test_get_default_driver_from_config(self, mock_load):
        """Returns CONF.drivers.default_driver"""
        self.config(default_driver='heat-k8s', group='drivers')
        mock_load.return_value = iter([self._make_entry_point('heat-k8s')])
        result = driver.Driver.get_default_driver()
        self.assertEqual('heat-k8s', result)
        mock_load.assert_called_once()

    @mock.patch.object(driver.Driver, 'load_entry_points', autospec=True)
    def test_get_default_driver_from_config_not_registered(self, mock_load):
        """Raises ClusterDriverNotSupported when driver is absent."""
        self.config(default_driver='typo-driver', group='drivers')
        mock_load.return_value = iter([self._make_entry_point('heat-k8s')])
        self.assertRaises(exception.ClusterDriverNotSupported,
                          driver.Driver.get_default_driver)

    @mock.patch.object(driver.Driver, 'load_entry_points', autospec=True)
    def test_get_default_driver_first_sorted(self, mock_load):
        """Returns the alphabetically first driver when config is not set."""
        mock_load.return_value = iter([
            self._make_entry_point('zebra_driver'),
            self._make_entry_point('alpha_driver'),
            self._make_entry_point('mango_driver'),
        ])
        result = driver.Driver.get_default_driver()
        self.assertEqual('alpha_driver', result)

    @mock.patch.object(driver.Driver, 'load_entry_points', autospec=True)
    def test_get_default_driver_no_drivers(self, mock_load):
        """Returns None when no drivers are available and config is not set."""
        mock_load.return_value = iter([])
        result = driver.Driver.get_default_driver()
        self.assertIsNone(result)


class _DummyDriver(driver.Driver):

    @property
    def provides(self):
        return []

    def create_cluster(self, context, cluster, cluster_create_timeout):
        pass

    def update_cluster(self, context, cluster, scale_manager=None,
                       rollback=False):
        pass

    def upgrade_cluster(self, context, cluster, cluster_template,
                        max_batch_size, nodegroup, scale_manager=None,
                        rollback=False):
        pass

    def delete_cluster(self, context, cluster):
        pass

    def resize_cluster(self, context, cluster, resize_manager,
                       node_count, nodes_to_remove, nodegroup=None):
        pass

    def create_nodegroup(self, context, cluster, nodegroup):
        pass

    def update_nodegroup(self, context, cluster, nodegroup):
        pass

    def delete_nodegroup(self, context, cluster, nodegroup):
        pass


class TestDriverValidationHooks(base.TestCase):

    @mock.patch.object(driver.Driver, 'get_driver', autospec=True)
    def test_get_driver_for_cluster_template(self, mock_get_driver):
        ct = mock.MagicMock(
            server_type='vm',
            cluster_distro='ubuntu',
            coe='kubernetes',
            driver='k8s_capi_v1',
        )
        expected = mock.MagicMock()
        mock_get_driver.return_value = expected

        result = driver.Driver.get_driver_for_cluster_template(ct)

        self.assertIs(expected, result)
        mock_get_driver.assert_called_once_with(
            'vm', 'ubuntu', 'kubernetes', 'k8s_capi_v1')

    def test_default_validation_hooks_are_noops(self):
        drv = _DummyDriver()
        ctx = mock.MagicMock()
        ct = mock.MagicMock()
        cluster = mock.MagicMock()
        ng = mock.MagicMock()

        self.assertIsNone(drv.validate_cluster_template_create(ctx, ct))
        self.assertIsNone(
            drv.validate_cluster_template_update(ctx, ct, {'labels'}))
        self.assertIsNone(
            drv.validate_cluster_create(
                ctx, cluster, master_count=1, node_count=2))
        self.assertIsNone(
            drv.validate_cluster_update(
                ctx, cluster, {'node_count'}, node_count=3))
        self.assertIsNone(
            drv.validate_cluster_resize(ctx, cluster, 3, [], ng))
        self.assertIsNone(
            drv.validate_cluster_upgrade(ctx, cluster, ct, 1, ng))
        self.assertIsNone(drv.validate_nodegroup_create(ctx, cluster, ng))
        self.assertIsNone(
            drv.validate_nodegroup_update(
                ctx, cluster, ng, {'max_node_count'}))

    @mock.patch.object(driver.Driver, 'get_driver', autospec=True)
    def test_get_driver_for_cluster_template_unset_driver(
            self, mock_get_driver):
        ctx = context.RequestContext(is_admin=False)
        ct = objects.ClusterTemplate(
            ctx, server_type='vm', cluster_distro='ubuntu', coe='kubernetes')
        driver.Driver.get_driver_for_cluster_template(ct)
        mock_get_driver.assert_called_once_with(
            'vm', 'ubuntu', 'kubernetes', None)

    @mock.patch.object(driver.Driver, 'get_driver', autospec=True)
    def test_get_driver_for_cluster_reuses_loaded_template(
            self, mock_get_driver):
        ctx = context.RequestContext(is_admin=False)
        ct = objects.ClusterTemplate(
            ctx, server_type='vm', cluster_distro='ubuntu', coe='kubernetes',
            driver='k8s_capi_v1')
        cluster = objects.Cluster(ctx, cluster_template=ct)
        with mock.patch.object(
                objects.ClusterTemplate, 'get_by_uuid',
                autospec=True) as mock_get_ct:
            driver.Driver.get_driver_for_cluster(ctx, cluster)
            mock_get_ct.assert_not_called()
        mock_get_driver.assert_called_once_with(
            'vm', 'ubuntu', 'kubernetes', 'k8s_capi_v1')

    def test_get_driver_rejects_disabled_named_driver(self):
        self.config(disabled_drivers=['disabled_drv'], group='drivers')
        self.assertRaises(
            exception.ClusterDriverNotSupported,
            driver.Driver.get_driver,
            'vm', 'ubuntu', 'kubernetes', 'disabled_drv')

    @mock.patch('stevedore.driver.DriverManager', autospec=True)
    def test_get_driver_rejects_unenabled_beta_named_driver(
            self, mock_driver_manager):
        class _BetaDriver(_DummyDriver):
            beta = True

        mock_driver_manager.return_value.driver = _BetaDriver
        self.config(enabled_beta_drivers=[], group='drivers')
        self.assertRaises(
            exception.ClusterTypeBetaNotEnabled,
            driver.Driver.get_driver,
            'vm', 'ubuntu', 'kubernetes', 'beta_drv')

        self.config(enabled_beta_drivers=['beta_drv'], group='drivers')
        res = driver.Driver.get_driver(
            'vm', 'ubuntu', 'kubernetes', 'beta_drv')
        self.assertIsInstance(res, _BetaDriver)

    @mock.patch.object(driver.Driver, 'get_driver', autospec=True)
    def test_get_driver_for_cluster_mock_cluster_fetches_template(
            self, mock_get_driver):
        ctx = context.RequestContext(is_admin=False)
        ct = objects.ClusterTemplate(
            ctx, uuid='11111111-1111-1111-1111-111111111111',
            server_type='vm', cluster_distro='ubuntu', coe='kubernetes',
            driver='k8s_capi_v1')
        mock_cluster = mock.MagicMock(cluster_template_id=ct.uuid)
        with mock.patch.object(
                objects.ClusterTemplate, 'get_by_uuid',
                autospec=True, return_value=ct) as mock_get_ct:
            driver.Driver.get_driver_for_cluster(ctx, mock_cluster)
            mock_get_ct.assert_called_once_with(ctx, ct.uuid)
        mock_get_driver.assert_called_once_with(
            'vm', 'ubuntu', 'kubernetes', 'k8s_capi_v1')

    @mock.patch.object(driver.Driver, 'get_driver', autospec=True)
    def test_get_driver_for_cluster_refetches_stale_template(
            self, mock_get_driver):
        ctx = context.RequestContext(is_admin=False)
        old_ct = objects.ClusterTemplate(
            ctx, uuid='11111111-1111-1111-1111-111111111111',
            server_type='vm', cluster_distro='ubuntu', coe='kubernetes',
            driver='old_drv')
        new_ct = objects.ClusterTemplate(
            ctx, uuid='22222222-2222-2222-2222-222222222222',
            server_type='vm', cluster_distro='ubuntu', coe='kubernetes',
            driver='new_drv')
        cluster = objects.Cluster(
            ctx, cluster_template_id=new_ct.uuid, cluster_template=old_ct)
        with mock.patch.object(
                objects.ClusterTemplate, 'get_by_uuid',
                autospec=True, return_value=new_ct) as mock_get_ct:
            driver.Driver.get_driver_for_cluster(ctx, cluster)
            mock_get_ct.assert_called_once_with(ctx, new_ct.uuid)
        mock_get_driver.assert_called_once_with(
            'vm', 'ubuntu', 'kubernetes', 'new_drv')
